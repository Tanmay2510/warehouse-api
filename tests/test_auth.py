import pytest
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import User
from tests.conftest import TEST_PASSWORD

pytestmark = pytest.mark.django_db
SHAPE = {"code", "detail", "field_errors"}


def login(client, username, password=TEST_PASSWORD):
    return client.post("/api/auth/token/", {"username": username, "password": password}, format="json")


def test_login_returns_tokens_and_role(anon, technician):
    resp = login(anon, "tech1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["access"] and body["refresh"]
    assert body["user"]["username"] == "tech1"
    assert body["user"]["role"] == "TECHNICIAN"
    assert "password" not in body["user"]


def test_wrong_password_is_401_in_uniform_shape(anon, technician):
    resp = login(anon, "tech1", "Wrong-password-123")
    assert resp.status_code == 401
    assert set(resp.json()) == SHAPE
    assert resp.json()["code"] == "no_active_account"


def test_missing_fields_are_field_errors(anon):
    resp = anon.post("/api/auth/token/", {}, format="json")
    assert resp.status_code == 400
    assert set(resp.json()["field_errors"]) == {"username", "password"}


def test_inactive_user_cannot_log_in(anon, make_user):
    make_user("gone", is_active=False)
    assert login(anon, "gone").status_code == 401


def test_me_requires_authentication(anon):
    resp = anon.get("/api/auth/me/")
    assert resp.status_code == 401
    assert resp.json()["code"] == "not_authenticated"


def test_me_returns_profile(client_for, auditor):
    resp = client_for(auditor).get("/api/auth/me/")
    assert resp.status_code == 200
    assert resp.json()["role"] == "AUDITOR"


def test_role_is_read_from_db_not_token(client_for, admin):
    client = client_for(admin)
    assert client.get("/api/users/").status_code == 200
    # Demote directly in the DB; the same, still-valid token loses admin access at once.
    User.objects.filter(pk=admin.pk).update(role=User.Role.AUDITOR)
    resp = client.get("/api/users/")
    assert resp.status_code == 403
    assert resp.json()["code"] == "permission_denied"
    assert client.get("/api/auth/me/").json()["role"] == "AUDITOR"


def test_deactivated_users_access_token_is_rejected_immediately(client_for, technician):
    client = client_for(technician)
    assert client.get("/api/auth/me/").status_code == 200
    User.objects.filter(pk=technician.pk).update(is_active=False)
    resp = client.get("/api/auth/me/")
    assert resp.status_code == 401
    assert set(resp.json()) == SHAPE


def test_refresh_rotates_and_old_refresh_is_blacklisted(anon, technician):
    first = login(anon, "tech1").json()["refresh"]
    resp = anon.post("/api/auth/refresh/", {"refresh": first}, format="json")
    assert resp.status_code == 200
    assert resp.json()["access"] and resp.json()["refresh"] != first
    reuse = anon.post("/api/auth/refresh/", {"refresh": first}, format="json")
    assert reuse.status_code == 401
    assert reuse.json()["code"] == "token_not_valid"


def test_logout_revokes_refresh_token(anon, technician):
    refresh = login(anon, "tech1").json()["refresh"]
    assert anon.post("/api/auth/logout/", {"refresh": refresh}, format="json").status_code == 200
    assert anon.post("/api/auth/refresh/", {"refresh": refresh}, format="json").status_code == 401


def test_login_is_throttled(anon, technician, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"login": "3/minute"})
    for _ in range(3):
        login(anon, "tech1", "Wrong-password-123")
    resp = login(anon, "tech1")
    assert resp.status_code == 429
    assert resp.json()["code"] == "throttled"
