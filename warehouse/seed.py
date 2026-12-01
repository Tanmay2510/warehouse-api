"""Synthetic sample stock and 7 days of history.

How the sample history relates to current state:
  The seed doesn't store daily totals. It writes real Pallet rows and LOAD/UNLOAD
  StockMovement rows with timestamps in the past: some opening stock loaded 8–20 days ago,
  then a few loads and unloads on each of the last 7 UTC days, with today's activity
  stopping before "now". The dashboard replays that log, so the history chart, the dashboard
  counts and the live map all come from the same records and always agree.
  Today's point equals the current stock.

Reproducibility:
  A fixed random seed picks the locations, products, quantities and times of day. All dates
  are relative to the moment of seeding. Two databases seeded with the same `now` are
  identical. Seeding at a different time produces the same pattern shifted to the new dates,
  except that today's events after the time of seeding are left out.

Safety:
  Sample data is written only when the warehouse has never had any stock activity (no
  pallets and no movements). Real data is never overwritten, and re-running the seed does
  not duplicate anything.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from random import Random

from django.db import transaction
from django.utils import timezone

from warehouse.models import COLUMNS, ROWS, TRANSFER_POINT, Location, Pallet, Shuttle, StockMovement

RANDOM_SEED = 20261201
OPENING_STOCK = 10
# Desired occupancy at the end of each of the last 7 days (oldest first).
DAILY_TARGETS = [11, 12, 10, 13, 15, 14, 16]
DAILY_CHURN = (1, 2)  # extra load+unload pairs per day, so traffic isn't one-directional

PRODUCTS = [
    ("Steel bolts M8", 200, 1200),
    ("Hex nuts M8", 500, 3000),
    ("Copper wire 2.5mm (spool)", 10, 60),
    ("PVC pipe 32mm", 40, 160),
    ("Cable ties 300mm", 1000, 5000),
    ("Wood screws 4x40", 400, 2400),
    ("Safety gloves (pair)", 50, 300),
    ("Packing tape 48mm", 36, 144),
]


def ensure_layout():
    """Make sure the 25 locations and the shuttle exist (also done by migration 0002;
    repeated here so seeding can repair a database whose rows were removed)."""
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.get_or_create(
                code=code, defaults={"column": column, "row": row, "is_transfer_point": code == TRANSFER_POINT}
            )
    Shuttle.objects.get_or_create(identifier="SHUTTLE-01", defaults={"status": "IDLE", "battery_pct": 87})


def ean13(rng):
    """A synthetic EAN-13 with a valid check digit (prefix 200-299 is reserved for internal use)."""
    body = "2" + "".join(str(rng.randrange(10)) for _ in range(11))
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


def _day_start(day):
    return datetime.combine(day, time.min, tzinfo=dt_timezone.utc)


class _Simulator:
    def __init__(self, rng, actor, storage):
        self.rng = rng
        self.actor = actor
        self.storage = storage
        self.in_stock = {}  # location code -> Pallet
        self.barcodes = set()
        self.counter = 0
        self.loads = self.unloads = 0

    def load(self, at):
        free = [loc for loc in self.storage if loc.code not in self.in_stock]
        location = self.rng.choice(free)
        name, low, high = self.rng.choice(PRODUCTS)
        barcode = ean13(self.rng)
        while barcode in self.barcodes:
            barcode = ean13(self.rng)
        self.barcodes.add(barcode)
        self.counter += 1
        pallet = Pallet.objects.create(
            pallet_number=f"PAL-{self.counter:04d}", barcode=barcode, product_name=name,
            quantity=self.rng.randint(low // 10, high // 10) * 10,
            location=location, loaded_at=at, loaded_by=self.actor,
        )
        StockMovement.objects.create(kind="LOAD", pallet=pallet, location=location,
                                     performed_by=self.actor, occurred_at=at)
        self.in_stock[location.code] = pallet
        self.loads += 1

    def unload(self, at):
        code = self.rng.choice(sorted(self.in_stock))
        pallet = self.in_stock.pop(code)
        location = pallet.location
        pallet.location = None
        pallet.unloaded_at = at
        pallet.unloaded_by = self.actor
        pallet.save(update_fields=["location", "unloaded_at", "unloaded_by"])
        StockMovement.objects.create(kind="UNLOAD", pallet=pallet, location=location,
                                     performed_by=self.actor, occurred_at=at)
        self.unloads += 1


def warehouse_has_activity():
    return Pallet.objects.exists() or StockMovement.objects.exists()


@transaction.atomic
def seed_sample_stock(*, actor=None, now=None, random_seed=RANDOM_SEED):
    """Write the sample stock and history. Returns a stats dict, or None if skipped."""
    if warehouse_has_activity():
        return None
    now = now or timezone.now()
    rng = Random(random_seed)
    storage = list(Location.objects.filter(is_transfer_point=False).order_by("row", "column"))
    sim = _Simulator(rng, actor, storage)
    today = now.astimezone(dt_timezone.utc).date()

    # Opening stock, loaded before the 7-day window.
    for _ in range(OPENING_STOCK):
        day = today - timedelta(days=rng.randint(8, 20))
        sim.load(_day_start(day) + timedelta(hours=rng.randint(7, 17), minutes=rng.randint(0, 59)))

    # Daily activity, oldest day first; times between 07:00 and 19:00 UTC, never after now.
    for offset, target in zip(range(6, -1, -1), DAILY_TARGETS):
        start = _day_start(today - timedelta(days=offset))
        window_start = start + timedelta(hours=7)
        window_end = min(start + timedelta(hours=19), now - timedelta(minutes=1))
        if window_end <= window_start:
            continue
        churn = rng.randint(*DAILY_CHURN)
        current = len(sim.in_stock)
        kinds = (["LOAD"] * (churn + max(0, target - current))
                 + ["UNLOAD"] * (churn + max(0, current - target)))
        rng.shuffle(kinds)
        span = window_end - window_start
        times = sorted(window_start + span * rng.random() for _ in kinds)
        for kind, at in zip(kinds, times):
            if kind == "LOAD" and len(sim.in_stock) < len(storage):
                sim.load(at)
            elif kind == "UNLOAD" and sim.in_stock:
                sim.unload(at)

    return {"pallets_in_stock": len(sim.in_stock), "loads": sim.loads, "unloads": sim.unloads}
