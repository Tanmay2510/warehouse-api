from datetime import datetime, timezone as dt_timezone
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from rest_framework.test import APIClient

from accounts.models import User
from config.env import cors_origins
from warehouse import services
from warehouse.models import Location, Pallet, StockMovement
from warehouse.reports import occupancy_history
from warehouse.seed import seed_sample_stock

pytestmark = pytest.mark.django_db

# Synthetic, test-only values (the real evaluator supplies its own via env).
EVAL_ENV = {
    "EVAL_ADMIN_USERNAME": "demo_admin",
    "EVAL_ADMIN_PASSWORD": "Admin-test-only-111",
    "EVAL_AUDITOR_USERNAME": "demo_auditor",
    "EVAL_AUDITOR_PASSWORD": "Auditor-test-only-222",
    "EVAL_TECHNICIAN_USERNAME": "demo_technician",
    "EVAL_TECHNICIAN_PASSWORD": "Tech-test-only-333",
}


@pytest.fixture
def eval_env(monkeypatch):
    for key, value in EVAL_ENV.items():
        monkeypatch.setenv(key, value)
    return EVAL_ENV


def seed():
    out = StringIO()
    call_command("seed_demo", stdout=out)
    return out.getvalue()


def login(username, password):
    return APIClient().post("/api/auth/token/", {"username": username, "password": password}, format="json")


def snapshot():
    return (
        User.objects.count(),
        Pallet.objects.count(),
        StockMovement.objects.count(),
        sorted(Pallet.objects.filter(Pallet.IN_STOCK).values_list("pallet_number", flat=True)),
    )


# --- demo accounts --------------------------------------------------------------------

def test_seed_creates_demo_accounts_that_can_log_in(eval_env):
    seed()
    for role, prefix in [("ADMIN", "ADMIN"), ("AUDITOR", "AUDITOR"), ("TECHNICIAN", "TECHNICIAN")]:
        resp = login(eval_env[f"EVAL_{prefix}_USERNAME"], eval_env[f"EVAL_{prefix}_PASSWORD"])
        assert resp.status_code == 200
        assert resp.json()["user"]["role"] == role


def test_seed_output_never_contains_passwords(eval_env):
    output = seed()
    for key, value in eval_env.items():
        if key.endswith("PASSWORD"):
            assert value not in output


def test_seed_is_idempotent(eval_env):
    seed()
    first = snapshot()
    output = seed()
    assert snapshot() == first
    assert "left unchanged" in output
    assert User.objects.filter(username__startswith="demo_").count() == 3


def test_seed_updates_existing_demo_account(eval_env, monkeypatch):
    seed()
    User.objects.filter(username="demo_auditor").update(role="TECHNICIAN", is_active=False)
    monkeypatch.setenv("EVAL_AUDITOR_PASSWORD", "Rotated-test-only-444")
    seed()
    user = User.objects.get(username="demo_auditor")
    assert (user.role, user.is_active) == ("AUDITOR", True)
    assert login("demo_auditor", "Rotated-test-only-444").status_code == 200
    assert login("demo_auditor", EVAL_ENV["EVAL_AUDITOR_PASSWORD"]).status_code == 401


def test_custom_usernames_are_honoured(eval_env, monkeypatch):
    monkeypatch.setenv("EVAL_TECHNICIAN_USERNAME", "eval_tech_x")
    seed()
    assert User.objects.get(username="eval_tech_x").role == "TECHNICIAN"


def test_missing_password_skips_account_without_failing(eval_env, monkeypatch):
    monkeypatch.delenv("EVAL_ADMIN_PASSWORD")
    output = seed()
    assert "skipped admin" in output
    assert not User.objects.filter(username="demo_admin").exists()
    assert User.objects.filter(username="demo_auditor").exists()


def test_seed_keeps_non_demo_users(eval_env, make_user):
    make_user("someone_else")
    seed()
    seed()
    assert User.objects.filter(username="someone_else").exists()


# --- sample warehouse data ----------------------------------------------------------------

def test_fresh_seed_produces_consistent_stock_and_history(eval_env):
    seed()
    in_stock = Pallet.objects.filter(Pallet.IN_STOCK).count()
    assert 8 <= in_stock <= 20
    history = occupancy_history(7)["points"]
    assert history[-1]["occupied"] == in_stock           # chart matches the live map
    assert len({p["occupied"] for p in history}) > 1     # history actually varies
    assert sum(p["loads"] for p in history[:-1]) > 0
    assert sum(p["unloads"] for p in history[:-1]) > 0
    # Every movement replays cleanly: one LOAD per pallet, UNLOAD only for unloaded ones.
    assert StockMovement.objects.filter(kind="LOAD").count() == Pallet.objects.count()
    assert StockMovement.objects.filter(kind="UNLOAD").count() == Pallet.objects.exclude(Pallet.IN_STOCK).count()
    # Sample operations are attributed to the demo technician.
    assert set(StockMovement.objects.values_list("performed_by__username", flat=True)) == {"demo_technician"}


def test_seed_never_writes_future_timestamps():
    now = datetime(2026, 11, 20, 8, 15, tzinfo=dt_timezone.utc)  # early in the working day
    seed_sample_stock(now=now)
    assert not StockMovement.objects.filter(occurred_at__gt=now).exists()


def test_seed_is_deterministic_for_a_given_time():
    now = datetime(2026, 11, 20, 21, 0, tzinfo=dt_timezone.utc)

    def run():
        seed_sample_stock(now=now)
        rows = list(Pallet.objects.order_by("pallet_number").values_list(
            "pallet_number", "barcode", "product_name", "quantity", "location__code", "loaded_at", "unloaded_at"))
        StockMovement.objects.all().delete()
        Pallet.objects.all().delete()
        return rows

    assert run() == run()


def test_seed_does_not_touch_existing_stock(eval_env, technician):
    pallet, _ = services.load_pallet(actor=technician, pallet_number="REAL-1", barcode="R1",
                                     product_name="Real goods", quantity=3, location="E5")
    output = seed()
    assert "left unchanged" in output
    assert list(Pallet.objects.values_list("pallet_number", flat=True)) == ["REAL-1"]


def test_seed_repairs_missing_layout(eval_env):
    Location.objects.filter(code="E5").delete()
    seed()
    assert Location.objects.count() == 25


# --- reset_demo -----------------------------------------------------------------------------

def test_reset_requires_matching_path_and_confirmation(eval_env, tmp_path):
    seed()
    before = snapshot()
    with pytest.raises(CommandError, match="does not match"):
        call_command("reset_demo", database_path=str(tmp_path / "other.sqlite3"), yes=True)
    with pytest.raises(CommandError, match="--yes"):
        call_command("reset_demo", database_path=str(connection.settings_dict["NAME"]))
    assert snapshot() == before


def test_reset_wipes_stock_keeps_users_and_reseeds(eval_env, technician):
    seed()
    free = Location.objects.filter(is_transfer_point=False, pallets__isnull=True).first()
    services.load_pallet(actor=technician, pallet_number="REAL-1", barcode="R1",
                         product_name="Real goods", quantity=3, location=free.code)
    users_before = User.objects.count()
    call_command("reset_demo", database_path=str(connection.settings_dict["NAME"]), yes=True,
                 stdout=StringIO())
    assert not Pallet.objects.filter(pallet_number="REAL-1").exists()
    assert Pallet.objects.filter(Pallet.IN_STOCK).count() > 0
    assert User.objects.count() == users_before          # accounts are never deleted
    assert occupancy_history(7)["points"][-1]["occupied"] == Pallet.objects.filter(Pallet.IN_STOCK).count()


# --- CORS origin handling ------------------------------------------------------------------

def test_cors_origins_are_normalized_with_loopback_aliases():
    assert cors_origins({"CORS_ALLOWED_ORIGINS": "http://127.0.0.1:5173/, https://ui.example.app"}) == [
        "http://127.0.0.1:5173", "http://localhost:5173", "https://ui.example.app",
    ]
