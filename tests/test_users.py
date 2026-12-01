import pytest

from accounts.models import User
from tests.conftest import TEST_PASSWORD

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "Another-test-pass-42"


def create_payload(**overrides):
    payload = {"username": "newtech", "password": NEW_PASSWORD, "role": "TECHNICIAN"}
    payload.update(overrides)
    return payload


def login(client, username, password):
    return client.post("/api/auth/token/", {"username": username, "password": password}, format="json")


# --- permissions matrix ---------------------------------------------------------

@pytest.mark.parametrize("method", ["get", "post"])
def test_non_admin_roles_are_forbidden(client_for, auditor, technician, method):
    for user in (auditor, technician):
        resp = getattr(client_for(user), method)("/api/users/", create_payload(), format="json")
        assert resp.status_code == 403
        assert resp.json()["code"] == "permission_denied"
    assert not User.objects.filter(username="newtech").exists()


def test_anonymous_is_401(anon):
    assert anon.get("/api/users/").status_code == 401


def test_non_admin_cannot_use_actions(client_for, technician, auditor):
    resp = client_for(technician).post(f"/api/users/{auditor.pk}/deactivate/")
    assert resp.status_code == 403
    auditor.refresh_from_db()
    assert auditor.is_active


# --- create ---------------------------------------------------------------------

def test_admin_creates_user_who_can_log_in(client_for, admin, anon):
    resp = client_for(admin).post("/api/users/", create_payload(first_name="Tea"), format="json")
    assert resp.status_code == 201
    assert resp.json()["role"] == "TECHNICIAN"
    assert resp.json()["first_name"] == "Tea"
    assert login(anon, "newtech", NEW_PASSWORD).status_code == 200


def test_admin_list_includes_inactive_users(client_for, admin, make_user):
    make_user("paused", is_active=False)
    names = {u["username"]: u["is_active"] for u in client_for(admin).get("/api/users/").json()}
    assert names["paused"] is False


def test_admin_cannot_create_admin(client_for, admin):
    resp = client_for(admin).post("/api/users/", create_payload(role="ADMIN"), format="json")
    assert resp.status_code == 400
    assert "role" in resp.json()["field_errors"]
    assert not User.objects.filter(username="newtech").exists()


def test_duplicate_username_is_case_insensitive(client_for, admin, technician):
    resp = client_for(admin).post("/api/users/", create_payload(username="TECH1"), format="json")
    assert resp.status_code == 400
    assert "username" in resp.json()["field_errors"]


@pytest.mark.parametrize("password", [
    "short-1",                 # too short
    "has a space in it 123",   # whitespace
    "x" * 129,                 # too long
    "123456789012345",         # numeric only
])
def test_weak_passwords_are_rejected(client_for, admin, password):
    resp = client_for(admin).post("/api/users/", create_payload(password=password), format="json")
    assert resp.status_code == 400
    assert "password" in resp.json()["field_errors"]


def test_unknown_fields_are_rejected(client_for, admin):
    resp = client_for(admin).post("/api/users/", create_payload(is_superuser=True), format="json")
    assert resp.status_code == 400
    assert resp.json()["field_errors"] == {"is_superuser": ["Unknown field."]}


# --- update ---------------------------------------------------------------------

def test_admin_changes_role(client_for, admin, technician):
    resp = client_for(admin).patch(f"/api/users/{technician.pk}/", {"role": "AUDITOR"}, format="json")
    assert resp.status_code == 200
    technician.refresh_from_db()
    assert technician.role == User.Role.AUDITOR


def test_admin_cannot_demote_self_or_other_admin(client_for, admin, make_user):
    other = make_user("admin2", User.Role.ADMIN)
    client = client_for(admin)
    for target in (admin, other):
        resp = client.patch(f"/api/users/{target.pk}/", {"role": "AUDITOR"}, format="json")
        assert resp.status_code == 403
        assert resp.json()["code"] == "admin_account_protected"
    assert User.objects.filter(role=User.Role.ADMIN).count() == 2


def test_put_and_delete_are_not_allowed(client_for, admin, technician):
    client = client_for(admin)
    assert client.put(f"/api/users/{technician.pk}/", {}, format="json").status_code == 405
    assert client.delete(f"/api/users/{technician.pk}/").status_code == 405
    assert User.objects.filter(pk=technician.pk).exists()


def test_unknown_user_is_404(client_for, admin):
    resp = client_for(admin).get("/api/users/999999/")
    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"


# --- deactivate / reactivate ------------------------------------------------------

def test_deactivate_removes_access_and_revokes_refresh(client_for, admin, technician, anon):
    refresh = login(anon, "tech1", TEST_PASSWORD).json()["refresh"]
    resp = client_for(admin).post(f"/api/users/{technician.pk}/deactivate/")
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    assert anon.post("/api/auth/refresh/", {"refresh": refresh}, format="json").status_code == 401
    assert login(anon, "tech1", TEST_PASSWORD).status_code == 401
    # The row is kept (history references it), not deleted.
    assert User.objects.filter(pk=technician.pk).exists()


def test_reactivate_restores_login(client_for, admin, make_user, anon):
    user = make_user("paused", is_active=False)
    assert client_for(admin).post(f"/api/users/{user.pk}/reactivate/").status_code == 200
    assert login(anon, "paused", TEST_PASSWORD).status_code == 200


def test_admin_cannot_deactivate_self(client_for, admin):
    resp = client_for(admin).post(f"/api/users/{admin.pk}/deactivate/")
    assert resp.status_code == 409
    assert resp.json()["code"] == "cannot_deactivate_self"


def test_admin_cannot_deactivate_other_admin(client_for, admin, make_user):
    other = make_user("admin2", User.Role.ADMIN)
    resp = client_for(admin).post(f"/api/users/{other.pk}/deactivate/")
    assert resp.status_code == 403
    other.refresh_from_db()
    assert other.is_active


# --- set password ---------------------------------------------------------------

def test_set_password_replaces_old_and_revokes_rotated_tokens(client_for, admin, technician, anon):
    first = login(anon, "tech1", TEST_PASSWORD).json()["refresh"]
    rotated = anon.post("/api/auth/refresh/", {"refresh": first}, format="json").json()["refresh"]

    resp = client_for(admin).post(f"/api/users/{technician.pk}/set-password/",
                                  {"password": NEW_PASSWORD}, format="json")
    assert resp.status_code == 204

    assert anon.post("/api/auth/refresh/", {"refresh": rotated}, format="json").status_code == 401
    assert login(anon, "tech1", TEST_PASSWORD).status_code == 401
    assert login(anon, "tech1", NEW_PASSWORD).status_code == 200


def test_set_password_validates_strength(client_for, admin, technician):
    resp = client_for(admin).post(f"/api/users/{technician.pk}/set-password/",
                                  {"password": "tech1tech1"}, format="json")
    assert resp.status_code == 400
    assert "password" in resp.json()["field_errors"]


def test_admin_can_change_own_password_but_not_other_admins(client_for, admin, make_user):
    other = make_user("admin2", User.Role.ADMIN)
    client = client_for(admin)
    own = client.post(f"/api/users/{admin.pk}/set-password/", {"password": NEW_PASSWORD}, format="json")
    assert own.status_code == 204
    theirs = client.post(f"/api/users/{other.pk}/set-password/", {"password": NEW_PASSWORD}, format="json")
    assert theirs.status_code == 403
    assert theirs.json()["code"] == "admin_account_protected"
