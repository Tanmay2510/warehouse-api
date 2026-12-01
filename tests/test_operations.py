import threading

import pytest
from django.db import connection

from accounts.models import User
from warehouse import services
from warehouse.models import Location, Pallet, Shuttle, StockMovement

LOAD_URL = "/api/operations/load/"
UNLOAD_URL = "/api/operations/unload/"


def load_payload(**overrides):
    payload = {
        "pallet_number": "P-001", "barcode": "4006381333931",
        "product_name": "Steel bolts M8", "quantity": 250, "location": "B2",
    }
    payload.update(overrides)
    return payload


def do_load(client, **overrides):
    return client.post(LOAD_URL, load_payload(**overrides), format="json")


def do_unload(client, location, pallet_id):
    return client.post(UNLOAD_URL, {"location": location, "pallet_id": pallet_id}, format="json")


def occupied_codes():
    return set(Pallet.objects.filter(Pallet.IN_STOCK).values_list("location__code", flat=True))


# --- permissions ----------------------------------------------------------------

@pytest.mark.django_db
def test_auditor_cannot_load_or_unload(client_for, auditor):
    client = client_for(auditor)
    assert do_load(client).status_code == 403
    assert do_unload(client, "B2", 1).status_code == 403
    assert not Pallet.objects.exists()


@pytest.mark.django_db
def test_anonymous_cannot_load(anon):
    assert do_load(anon).status_code == 401


@pytest.mark.django_db
def test_admin_can_load(client_for, admin):
    assert do_load(client_for(admin)).status_code == 201


# --- load -------------------------------------------------------------------------

@pytest.mark.django_db
def test_load_places_pallet_and_logs_movement(client_for, technician):
    resp = do_load(client_for(technician), pallet_number=" p-001 ", location="b2",
                   product_name="  Steel   bolts M8 ")
    assert resp.status_code == 201
    body = resp.json()
    assert body["pallet"]["pallet_number"] == "P-001"          # trimmed + upper-cased
    assert body["pallet"]["product_name"] == "Steel bolts M8"  # whitespace collapsed
    assert body["pallet"]["location"] == "B2"
    assert body["pallet"]["loaded_by"] == "tech1"
    assert body["movement"]["kind"] == "LOAD"
    assert body["summary"] == {"occupied": 1, "free": 23, "storage_capacity": 24}
    assert occupied_codes() == {"B2"}
    movement = StockMovement.objects.get()
    assert movement.performed_by == technician and movement.location.code == "B2"


@pytest.mark.django_db
def test_load_into_occupied_location_is_409(client_for, technician):
    client = client_for(technician)
    do_load(client)
    resp = do_load(client, pallet_number="P-002", barcode="999")
    assert resp.status_code == 409
    assert resp.json()["code"] == "location_occupied"
    assert "location" in resp.json()["field_errors"]
    assert Pallet.objects.count() == 1


@pytest.mark.django_db
def test_load_same_pallet_twice_is_409(client_for, technician):
    client = client_for(technician)
    do_load(client)
    resp = do_load(client, location="C3", barcode="999", pallet_number="p-001")
    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicate_pallet"
    assert "B2" in resp.json()["detail"]


@pytest.mark.django_db
def test_load_same_barcode_twice_is_409(client_for, technician):
    client = client_for(technician)
    do_load(client)
    resp = do_load(client, location="C3", pallet_number="P-002")
    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicate_barcode"


@pytest.mark.django_db
@pytest.mark.parametrize("field, value", [
    ("location", "A1"),
    ("location", "F1"),
    ("location", "B6"),
    ("location", ""),
    ("quantity", 0),
    ("quantity", -5),
    ("quantity", 100_001),
    ("quantity", "12.5"),
    ("quantity", "lots"),
    ("pallet_number", ""),
    ("pallet_number", "P 001"),
    ("pallet_number", "X" * 33),
    ("barcode", "   "),
    ("barcode", "abc def"),
    ("product_name", "   "),
    ("product_name", "bad\x00name"),
])
def test_invalid_load_input_is_field_error(client_for, technician, field, value):
    resp = do_load(client_for(technician), **{field: value})
    assert resp.status_code == 400
    assert resp.json()["code"] == "validation_error"
    assert field in resp.json()["field_errors"]
    assert not Pallet.objects.exists()


@pytest.mark.django_db
def test_load_missing_fields_and_unknown_fields(client_for, technician):
    client = client_for(technician)
    resp = client.post(LOAD_URL, {}, format="json")
    assert set(resp.json()["field_errors"]) == {
        "pallet_number", "barcode", "product_name", "quantity", "location"}
    resp = client.post(LOAD_URL, load_payload(loaded_by=1), format="json")
    assert resp.json()["field_errors"] == {"loaded_by": ["Unknown field."]}


@pytest.mark.django_db
def test_operations_blocked_while_shuttle_unavailable(client_for, technician):
    client = client_for(technician)
    pallet_id = do_load(client).json()["pallet"]["id"]
    Shuttle.objects.update(status=Shuttle.Status.ERROR)
    resp = do_load(client, location="C3", pallet_number="P-002", barcode="999")
    assert resp.status_code == 409
    assert resp.json()["code"] == "shuttle_unavailable"
    assert do_unload(client, "B2", pallet_id).json()["code"] == "shuttle_unavailable"
    assert occupied_codes() == {"B2"}


@pytest.mark.django_db
def test_full_warehouse_rejects_further_loads(client_for, technician):
    client = client_for(technician)
    storage = Location.objects.filter(is_transfer_point=False)
    for i, loc in enumerate(storage):
        assert do_load(client, pallet_number=f"P-{i}", barcode=f"B{i}", location=loc.code).status_code == 201
    body = client.get("/api/warehouse/map/").json()
    assert (body["occupied"], body["free"]) == (24, 0)
    resp = do_load(client, pallet_number="P-X", barcode="BX", location="C3")
    assert resp.json()["code"] == "location_occupied"


# --- unload -----------------------------------------------------------------------

@pytest.mark.django_db
def test_unload_removes_pallet_from_stock(client_for, technician, auditor):
    client = client_for(technician)
    pallet_id = do_load(client).json()["pallet"]["id"]
    resp = do_unload(client, "b2", pallet_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["pallet"]["status"] == "UNLOADED"
    assert body["pallet"]["location"] is None
    assert body["pallet"]["unloaded_by"] == "tech1"
    assert body["movement"]["kind"] == "UNLOAD" and body["movement"]["location"] == "B2"
    assert body["summary"]["occupied"] == 0
    # Another session sees the change on its next poll.
    b2 = next(l for l in client_for(auditor).get("/api/warehouse/map/").json()["locations"] if l["code"] == "B2")
    assert b2["is_occupied"] is False
    # The pallet record and both movements remain for inspection.
    assert list(StockMovement.objects.order_by("id").values_list("kind", flat=True)) == ["LOAD", "UNLOAD"]


@pytest.mark.django_db
def test_unload_empty_location_is_409(client_for, technician):
    resp = do_unload(client_for(technician), "C3", 1)
    assert resp.status_code == 409
    assert resp.json()["code"] == "location_empty"


@pytest.mark.django_db
def test_unload_twice_is_409(client_for, technician):
    client = client_for(technician)
    pallet_id = do_load(client).json()["pallet"]["id"]
    assert do_unload(client, "B2", pallet_id).status_code == 200
    assert do_unload(client, "B2", pallet_id).json()["code"] == "location_empty"


@pytest.mark.django_db
def test_unload_stale_selection_is_409_and_changes_nothing(client_for, technician):
    client = client_for(technician)
    first = do_load(client).json()["pallet"]["id"]
    do_unload(client, "B2", first)
    second = do_load(client, pallet_number="P-002", barcode="999").json()["pallet"]["id"]
    # A user who still sees the first pallet at B2 tries to unload it.
    resp = do_unload(client, "B2", first)
    assert resp.status_code == 409
    assert resp.json()["code"] == "stale_state"
    assert Pallet.objects.get(pk=second).location.code == "B2"


@pytest.mark.django_db
@pytest.mark.parametrize("location", ["A1", "Z9"])
def test_unload_invalid_location_is_400(client_for, technician, location):
    resp = do_unload(client_for(technician), location, 1)
    assert resp.status_code == 400
    assert "location" in resp.json()["field_errors"]


@pytest.mark.django_db
def test_pallet_can_be_reloaded_after_unload(client_for, technician):
    client = client_for(technician)
    first = do_load(client).json()["pallet"]["id"]
    do_unload(client, "B2", first)
    resp = do_load(client, location="E5")
    assert resp.status_code == 201
    assert resp.json()["pallet"]["id"] != first


# --- concurrency --------------------------------------------------------------------

def run_concurrently(*fns):
    """Run each fn in its own thread (own DB connection), released together."""
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def worker(index, fn):
        try:
            barrier.wait()
            results[index] = ("ok", fn())
        except Exception as exc:  # noqa: BLE001 - recorded for assertions
            results[index] = ("error", exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_loads_into_same_location_one_wins():
    tech_a = User.objects.create_user("tech_a", password="Test-only-pass-91x", role="TECHNICIAN")
    tech_b = User.objects.create_user("tech_b", password="Test-only-pass-91x", role="TECHNICIAN")

    def load(user, n):
        return lambda: services.load_pallet(
            actor=user, pallet_number=f"P-{n}", barcode=f"BC-{n}",
            product_name="Race", quantity=1, location="C3",
        )

    results = run_concurrently(load(tech_a, 1), load(tech_b, 2))
    outcomes = sorted(kind for kind, _ in results)
    assert outcomes == ["error", "ok"], results
    error = next(value for kind, value in results if kind == "error")
    assert getattr(error, "error_code", None) == "location_occupied", repr(error)
    assert Pallet.objects.filter(location__code="C3").count() == 1
    assert StockMovement.objects.count() == 1


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_unloads_of_same_pallet_one_wins():
    tech = User.objects.create_user("tech_c", password="Test-only-pass-91x", role="TECHNICIAN")
    pallet, _ = services.load_pallet(actor=tech, pallet_number="P-1", barcode="BC-1",
                                     product_name="Race", quantity=1, location="D4")

    def unload():
        return services.unload_pallet(actor=tech, location="D4", pallet_id=pallet.pk)

    results = run_concurrently(unload, unload)
    assert sorted(kind for kind, _ in results) == ["error", "ok"], results
    error = next(value for kind, value in results if kind == "error")
    assert getattr(error, "error_code", None) == "location_empty", repr(error)
    assert StockMovement.objects.filter(kind="UNLOAD").count() == 1
