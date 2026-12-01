from datetime import timedelta, timezone as dt_timezone

import pytest
from django.utils import timezone

from warehouse import services
from warehouse.models import Location, Pallet, StockMovement
from warehouse.reports import occupancy_history

pytestmark = pytest.mark.django_db


def noon(days_ago):
    """A moment exactly `days_ago` whole days before now (minus a second).

    Subtracting whole days keeps the time of day, so the event falls on UTC date
    today - days_ago and is never in the future, whatever time the suite runs.
    """
    return timezone.now() - timedelta(days=days_ago, seconds=1)


def past_stay(code, number, loaded_days_ago, unloaded_days_ago=None, product="Widgets", qty=5):
    """Create a pallet stay with matching LOAD/UNLOAD movements at past timestamps."""
    location = Location.objects.get(code=code)
    loaded_at = noon(loaded_days_ago)
    unloaded_at = noon(unloaded_days_ago) if unloaded_days_ago is not None else None
    pallet = Pallet.objects.create(
        pallet_number=number, barcode=f"BC-{number}", product_name=product, quantity=qty,
        location=None if unloaded_at else location, loaded_at=loaded_at, unloaded_at=unloaded_at,
    )
    StockMovement.objects.create(kind="LOAD", pallet=pallet, location=location, occurred_at=loaded_at)
    if unloaded_at:
        StockMovement.objects.create(kind="UNLOAD", pallet=pallet, location=location, occurred_at=unloaded_at)
    return pallet


# --- permissions ----------------------------------------------------------------------

@pytest.mark.parametrize("url", ["/api/dashboard/summary/", "/api/dashboard/history/", "/api/movements/"])
def test_dashboard_is_for_auditors_and_admins(client_for, admin, auditor, technician, anon, url):
    assert client_for(auditor).get(url).status_code == 200
    assert client_for(admin).get(url).status_code == 200
    resp = client_for(technician).get(url)
    assert resp.status_code == 403
    assert resp.json()["code"] == "permission_denied"
    assert anon.get(url).status_code == 401


# --- history ------------------------------------------------------------------------

def test_history_replays_movement_log_per_day(client_for, auditor):
    past_stay("B1", "P-A", loaded_days_ago=5, unloaded_days_ago=2)   # in stock days -5..-3
    past_stay("B2", "P-B", loaded_days_ago=3)                         # in stock from day -3
    past_stay("B3", "P-C", loaded_days_ago=0)                         # loaded today

    body = client_for(auditor).get("/api/dashboard/history/").json()
    points = body["points"]
    assert body["days"] == 7 and body["timezone"] == "UTC" and "end of each UTC day" in body["definition"]
    assert [p["occupied"] for p in points] == [0, 1, 1, 2, 1, 1, 2]
    assert [p["free"] for p in points] == [24, 23, 23, 22, 23, 23, 22]
    assert [p["loads"] for p in points] == [0, 1, 0, 1, 0, 0, 1]
    assert [p["unloads"] for p in points] == [0, 0, 0, 0, 1, 0, 0]
    assert [p["is_today"] for p in points] == [False] * 6 + [True]


def test_history_dates_are_consecutive_and_end_today(client_for, auditor):
    points = client_for(auditor).get("/api/dashboard/history/").json()["points"]
    today = timezone.now().astimezone(dt_timezone.utc).date()
    assert [p["date"] for p in points] == [(today - timedelta(days=6 - i)).isoformat() for i in range(7)]


def test_todays_point_matches_live_map_after_operations(client_for, auditor, technician):
    past_stay("C1", "P-OLD", loaded_days_ago=4)
    p1, _ = services.load_pallet(actor=technician, pallet_number="P-1", barcode="1",
                                 product_name="x", quantity=1, location="D1")
    services.load_pallet(actor=technician, pallet_number="P-2", barcode="2",
                         product_name="x", quantity=1, location="D2")
    services.unload_pallet(actor=technician, location="D1", pallet_id=p1.pk)

    client = client_for(auditor)
    today = client.get("/api/dashboard/history/").json()["points"][-1]
    live = client.get("/api/warehouse/map/").json()
    assert (today["occupied"], today["free"]) == (live["occupied"], live["free"]) == (2, 22)
    assert (today["loads"], today["unloads"]) == (2, 1)


def test_history_ignores_events_before_the_window_only_for_daily_counts():
    past_stay("E5", "P-ANCIENT", loaded_days_ago=30)  # still in stock, loaded long ago
    points = occupancy_history(7)["points"]
    assert all(p["occupied"] == 1 for p in points)
    assert sum(p["loads"] for p in points) == 0


@pytest.mark.parametrize("days, status, length", [
    ("1", 200, 1), ("31", 200, 31), ("0", 400, None), ("32", 400, None), ("week", 400, None),
])
def test_history_days_parameter(client_for, auditor, days, status, length):
    resp = client_for(auditor).get(f"/api/dashboard/history/?days={days}")
    assert resp.status_code == status
    if length:
        assert len(resp.json()["points"]) == length
    else:
        assert "days" in resp.json()["field_errors"]


def test_history_is_one_query(client_for, auditor, django_assert_max_num_queries):
    past_stay("B1", "P-A", loaded_days_ago=5, unloaded_days_ago=2)
    client = client_for(auditor)
    with django_assert_max_num_queries(2):  # auth user + one aggregate
        assert client.get("/api/dashboard/history/?days=31").status_code == 200


# --- summary --------------------------------------------------------------------------

def test_summary_reports_stock_and_activity(client_for, auditor, technician):
    past_stay("B1", "P-OLD", loaded_days_ago=3, product="Bolts", qty=100)
    past_stay("B2", "P-GONE", loaded_days_ago=5, unloaded_days_ago=1, product="Nuts", qty=7)
    services.load_pallet(actor=technician, pallet_number="P-NEW", barcode="N1",
                         product_name="Bolts", quantity=20, location="C2")
    services.load_pallet(actor=technician, pallet_number="P-W", barcode="W1",
                         product_name="Washers", quantity=500, location="C3")

    body = client_for(auditor).get("/api/dashboard/summary/").json()
    assert (body["occupied"], body["free"], body["occupancy_pct"]) == (3, 21, 12.5)
    assert body["total_quantity"] == 620
    assert body["distinct_products"] == 2
    assert body["products"] == [
        {"product_name": "Washers", "pallets": 1, "quantity": 500},
        {"product_name": "Bolts", "pallets": 2, "quantity": 120},
    ]
    assert body["longest_stored"][0]["pallet_number"] == "P-OLD"
    assert body["longest_stored"][0]["days_in_stock"] == 3
    assert body["movements"]["today"] == {"loads": 2, "unloads": 0}
    assert body["movements"]["last_7_days"] == {"loads": 4, "unloads": 1}
    assert [m["pallet_number"] for m in body["recent_movements"][:2]] == ["P-W", "P-NEW"]
    assert body["recent_movements"][0]["performed_by"] == "tech1"


def test_summary_of_empty_warehouse(client_for, auditor):
    body = client_for(auditor).get("/api/dashboard/summary/").json()
    assert (body["occupied"], body["free"], body["total_quantity"]) == (0, 24, 0)
    assert body["products"] == [] and body["recent_movements"] == []


# --- movement log -------------------------------------------------------------------------

def test_movement_log_filters(client_for, auditor):
    past_stay("B1", "P-A", loaded_days_ago=5, unloaded_days_ago=2)
    past_stay("B2", "P-B", loaded_days_ago=3)
    client = client_for(auditor)

    body = client.get("/api/movements/").json()
    assert body["count"] == 3
    assert [m["kind"] for m in body["results"]] == ["UNLOAD", "LOAD", "LOAD"]  # newest first
    assert client.get("/api/movements/?kind=UNLOAD").json()["count"] == 1
    assert client.get("/api/movements/?location=b1").json()["count"] == 2
    resp = client.get("/api/movements/?kind=MOVE")
    assert resp.status_code == 400 and "kind" in resp.json()["field_errors"]


def test_day_boundaries_are_utc_and_end_exclusive():
    """An event at 23:59:59 belongs to that day; one at exactly 00:00:00 to the next."""
    from datetime import datetime

    utc = dt_timezone.utc
    now = datetime(2026, 11, 20, 0, 30, tzinfo=utc)  # early morning: today has barely begun
    b1, b2 = Location.objects.get(code="B1"), Location.objects.get(code="B2")
    late = datetime(2026, 11, 18, 23, 59, 59, tzinfo=utc)
    midnight = datetime(2026, 11, 19, 0, 0, 0, tzinfo=utc)
    p1 = Pallet.objects.create(pallet_number="P-1", barcode="1", product_name="x", quantity=1,
                               location=b1, loaded_at=late)
    p2 = Pallet.objects.create(pallet_number="P-2", barcode="2", product_name="x", quantity=1,
                               location=b2, loaded_at=midnight)
    StockMovement.objects.create(kind="LOAD", pallet=p1, location=b1, occurred_at=late)
    StockMovement.objects.create(kind="LOAD", pallet=p2, location=b2, occurred_at=midnight)

    points = occupancy_history(3, now=now)["points"]
    assert [p["date"] for p in points] == ["2026-11-18", "2026-11-19", "2026-11-20"]
    assert [p["occupied"] for p in points] == [1, 2, 2]
    assert [p["loads"] for p in points] == [1, 1, 0]
