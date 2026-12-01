from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from warehouse.models import Location, Pallet, Shuttle

pytestmark = pytest.mark.django_db


def put_pallet(code, number="P-001", barcode="BC-001", product="Widgets", qty=10, user=None):
    return Pallet.objects.create(
        pallet_number=number, barcode=barcode, product_name=product, quantity=qty,
        location=Location.objects.get(code=code), loaded_at=timezone.now(), loaded_by=user,
    )


def unload(pallet):
    pallet.location = None
    pallet.unloaded_at = timezone.now()
    pallet.save()


# --- layout from migrations ---------------------------------------------------------

def test_migration_creates_fixed_layout_and_shuttle():
    codes = list(Location.objects.values_list("code", flat=True))
    assert len(codes) == 25
    assert codes[:6] == ["A1", "B1", "C1", "D1", "E1", "A2"]
    assert list(Location.objects.filter(is_transfer_point=True).values_list("code", flat=True)) == ["A1"]
    assert Shuttle.objects.count() == 1


# --- map ----------------------------------------------------------------------------

def test_map_requires_authentication(anon):
    assert anon.get("/api/warehouse/map/").status_code == 401


def test_every_role_can_view_map(client_for, admin, auditor, technician):
    for user in (admin, auditor, technician):
        assert client_for(user).get("/api/warehouse/map/").status_code == 200


def test_empty_map(client_for, auditor):
    body = client_for(auditor).get("/api/warehouse/map/").json()
    assert body["storage_capacity"] == 24
    assert (body["occupied"], body["free"]) == (0, 24)
    assert body["transfer_point"] == "A1"
    assert len(body["locations"]) == 25
    a1 = body["locations"][0]
    assert a1["code"] == "A1" and a1["kind"] == "TRANSFER" and a1["pallet"] is None


def test_map_shows_occupied_location_with_pallet(client_for, auditor, technician):
    put_pallet("B2", user=technician)
    body = client_for(auditor).get("/api/warehouse/map/").json()
    assert (body["occupied"], body["free"]) == (1, 23)
    b2 = next(loc for loc in body["locations"] if loc["code"] == "B2")
    assert b2["is_occupied"] is True
    assert b2["pallet"]["pallet_number"] == "P-001"
    assert b2["pallet"]["quantity"] == 10


def test_map_query_count_is_constant(client_for, auditor, django_assert_max_num_queries):
    for i, code in enumerate(["B1", "C3", "E5"]):
        put_pallet(code, number=f"P-{i}", barcode=f"BC-{i}")
    client = client_for(auditor)
    # Auth user lookup + locations + prefetched pallets (+ loaded_by), regardless of pallet count.
    with django_assert_max_num_queries(4):
        assert client.get("/api/warehouse/map/").status_code == 200


# --- location / pallet detail -------------------------------------------------------------

def test_location_detail_includes_full_pallet(client_for, auditor, technician):
    put_pallet("C4", user=technician)
    body = client_for(auditor).get("/api/locations/c4/").json()  # case-insensitive code
    assert body["code"] == "C4"
    assert body["pallet"]["status"] == "IN_STOCK"
    assert body["pallet"]["loaded_by"] == "tech1"
    assert body["pallet"]["location"] == "C4"


def test_unknown_location_is_404(client_for, auditor):
    resp = client_for(auditor).get("/api/locations/F9/")
    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"


def test_pallet_detail_after_unload(client_for, auditor):
    pallet = put_pallet("D2")
    unload(pallet)
    body = client_for(auditor).get(f"/api/pallets/{pallet.pk}/").json()
    assert body["status"] == "UNLOADED"
    assert body["location"] is None
    assert body["unloaded_at"] is not None


def test_pallet_list_filters_and_search(client_for, auditor):
    put_pallet("B1", number="P-100", barcode="111", product="Blue paint")
    gone = put_pallet("B2", number="P-200", barcode="222", product="Red paint")
    unload(gone)
    client = client_for(auditor)

    def numbers(query=""):
        body = client.get(f"/api/pallets/{query}").json()
        return [p["pallet_number"] for p in body["results"]]

    assert numbers() == ["P-100"]                       # default: in stock only
    assert numbers("?status=unloaded") == ["P-200"]
    assert sorted(numbers("?status=all")) == ["P-100", "P-200"]
    assert numbers("?status=all&q=red") == ["P-200"]
    resp = client.get("/api/pallets/?status=bogus")
    assert resp.status_code == 400
    assert "status" in resp.json()["field_errors"]


# --- shuttle --------------------------------------------------------------------------------

def test_shuttle_status_from_db(client_for, technician):
    Shuttle.objects.update(battery_pct=42, status=Shuttle.Status.CHARGING)
    body = client_for(technician).get("/api/shuttle/").json()
    assert body["identifier"] == "SHUTTLE-01"
    assert body["status"] == "CHARGING"
    assert body["battery_pct"] == 42


# --- database invariants (backstops for the services in slice 4) ---------------------------

def assert_integrity_error(fn):
    with pytest.raises(IntegrityError), transaction.atomic():
        fn()


def test_one_pallet_per_location():
    put_pallet("B2")
    assert_integrity_error(lambda: put_pallet("B2", number="P-2", barcode="BC-2"))


def test_pallet_number_and_barcode_unique_while_in_stock():
    put_pallet("B2", number="P-1", barcode="BC-1")
    assert_integrity_error(lambda: put_pallet("B3", number="P-1", barcode="BC-9"))
    assert_integrity_error(lambda: put_pallet("B3", number="P-9", barcode="BC-1"))


def test_pallet_number_can_return_after_unload():
    first = put_pallet("B2", number="P-1", barcode="BC-1")
    unload(first)
    second = put_pallet("B3", number="P-1", barcode="BC-1")
    assert second.pk != first.pk


def test_quantity_must_be_positive():
    assert_integrity_error(lambda: put_pallet("B2", qty=0))


def test_pallet_state_must_be_consistent():
    pallet = put_pallet("B2")
    pallet.unloaded_at = timezone.now() - timedelta(minutes=1)  # unloaded but still placed
    assert_integrity_error(pallet.save)


def test_only_a1_can_be_transfer_point():
    assert_integrity_error(lambda: Location.objects.filter(code="B2").update(is_transfer_point=True))


def test_battery_cannot_exceed_100():
    assert_integrity_error(lambda: Shuttle.objects.update(battery_pct=101))
