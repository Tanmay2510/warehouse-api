import pytest
from django.db import IntegrityError

from accounts.models import User


@pytest.mark.django_db
def test_health_is_public_and_checks_db(client):
    resp = client.get("/health/")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_unknown_url_returns_uniform_json_404(client):
    resp = client.get("/no-such-page/")
    assert resp.status_code == 404
    assert resp.json() == {"code": "not_found", "detail": "Not found.", "field_errors": {}}


@pytest.mark.django_db
def test_new_user_defaults_to_read_only_auditor_role():
    user = User.objects.create_user(username="u1", password="a-long-test-pass-1")
    assert user.role == User.Role.AUDITOR
    assert user.is_auditor_role and not user.is_admin_role


@pytest.mark.django_db
def test_db_rejects_unknown_role():
    with pytest.raises(IntegrityError):
        User.objects.create(username="u2", role="SUPERHERO")
