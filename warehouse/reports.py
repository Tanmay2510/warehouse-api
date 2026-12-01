"""Read-only aggregates for the auditor dashboard.

History definition (also returned by the API, so the chart can show it):
  For each UTC calendar day D, `occupied` is the number of storage locations holding a
  pallet at the end of D: LOADs with occurred_at < end(D) minus UNLOADs with
  occurred_at < end(D). For today, end(D) is "now", so today's point always equals the live
  map. `free` = 24 - occupied. `loads` and `unloads` count the movements during D.
History is replayed from the StockMovement log, the same records the live operations
write, so seeded history and real activity follow one definition.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.db.models import Count, Q, Sum
from django.utils import timezone

from warehouse.models import STORAGE_CAPACITY, Pallet, StockMovement

HISTORY_DEFINITION = (
    "occupied = storage locations holding a pallet at the end of each UTC day "
    "(today: as of now), replayed from the load/unload log; "
    f"free = {STORAGE_CAPACITY} - occupied; loads/unloads = movements during that day."
)

LOAD = StockMovement.Kind.LOAD
UNLOAD = StockMovement.Kind.UNLOAD


def _day_start(day):
    return datetime.combine(day, time.min, tzinfo=dt_timezone.utc)


def occupancy_history(days, now=None):
    """One point per UTC day for the last `days` days, oldest first, ending today.
    Runs as a single aggregate query."""
    now = now or timezone.now()
    today = now.astimezone(dt_timezone.utc).date()
    dates = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]

    aggregates = {}
    for i, day in enumerate(dates):
        start = _day_start(day)
        end = min(start + timedelta(days=1), now)
        aggregates[f"in_{i}"] = Count("id", filter=Q(kind=LOAD, occurred_at__lt=end))
        aggregates[f"out_{i}"] = Count("id", filter=Q(kind=UNLOAD, occurred_at__lt=end))
        during = Q(occurred_at__gte=start, occurred_at__lt=end)
        aggregates[f"loads_{i}"] = Count("id", filter=Q(kind=LOAD) & during)
        aggregates[f"unloads_{i}"] = Count("id", filter=Q(kind=UNLOAD) & during)
    totals = StockMovement.objects.aggregate(**aggregates)

    points = []
    for i, day in enumerate(dates):
        occupied = totals[f"in_{i}"] - totals[f"out_{i}"]
        points.append({
            "date": day.isoformat(),
            "occupied": occupied,
            "free": STORAGE_CAPACITY - occupied,
            "loads": totals[f"loads_{i}"],
            "unloads": totals[f"unloads_{i}"],
            "is_today": day == today,
        })
    return {
        "timezone": "UTC",
        "as_of": now,
        "days": days,
        "storage_capacity": STORAGE_CAPACITY,
        "definition": HISTORY_DEFINITION,
        "points": points,
    }


def dashboard_summary(now=None):
    now = now or timezone.now()
    in_stock = Pallet.objects.filter(Pallet.IN_STOCK)
    stock = in_stock.aggregate(pallets=Count("id"), quantity=Sum("quantity"))
    occupied = stock["pallets"]

    products = list(
        in_stock.values("product_name")
        .annotate(pallets=Count("id"), quantity=Sum("quantity"))
        .order_by("-quantity", "product_name")
    )
    longest_stored = [
        {
            "pallet_id": p.id,
            "pallet_number": p.pallet_number,
            "product_name": p.product_name,
            "location": p.location.code,
            "loaded_at": p.loaded_at,
            "days_in_stock": (now - p.loaded_at).days,
        }
        for p in in_stock.select_related("location").order_by("loaded_at", "id")[:5]
    ]

    today_start = _day_start(now.astimezone(dt_timezone.utc).date())
    week_start = today_start - timedelta(days=6)
    counts = StockMovement.objects.aggregate(
        loads_today=Count("id", filter=Q(kind=LOAD, occurred_at__gte=today_start)),
        unloads_today=Count("id", filter=Q(kind=UNLOAD, occurred_at__gte=today_start)),
        loads_7d=Count("id", filter=Q(kind=LOAD, occurred_at__gte=week_start)),
        unloads_7d=Count("id", filter=Q(kind=UNLOAD, occurred_at__gte=week_start)),
    )

    return {
        "as_of": now,
        "storage_capacity": STORAGE_CAPACITY,
        "occupied": occupied,
        "free": STORAGE_CAPACITY - occupied,
        "occupancy_pct": round(100 * occupied / STORAGE_CAPACITY, 1),
        "total_quantity": stock["quantity"] or 0,
        "distinct_products": len(products),
        "products": products,
        "longest_stored": longest_stored,
        "movements": {
            "today": {"loads": counts["loads_today"], "unloads": counts["unloads_today"]},
            "last_7_days": {"loads": counts["loads_7d"], "unloads": counts["unloads_7d"]},
        },
    }
