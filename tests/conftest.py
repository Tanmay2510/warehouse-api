import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User

# Synthetic test-only password (satisfies the 12+ chars / no whitespace policy).
TEST_PASSWORD = "Test-only-pass-91x"


@pytest.fixture(autouse=True)
def _fast_password_hashing(settings):
    # Django 6's PBKDF2 default is deliberately slow; tests only need correctness.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def _clear_cache():
    # Throttle counters live in the cache; keep tests independent.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_user(db):
    def _make(username, role=User.Role.TECHNICIAN, password=TEST_PASSWORD, **extra):
        return User.objects.create_user(username=username, password=password, role=role, **extra)
    return _make


@pytest.fixture
def admin(make_user):
    return make_user("admin1", User.Role.ADMIN)


@pytest.fixture
def auditor(make_user):
    return make_user("auditor1", User.Role.AUDITOR)


@pytest.fixture
def technician(make_user):
    return make_user("tech1", User.Role.TECHNICIAN)


@pytest.fixture
def client_for():
    """APIClient authenticated with a real JWT access token for `user`."""
    def _client(user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
        return client
    return _client


@pytest.fixture
def anon():
    return APIClient()
