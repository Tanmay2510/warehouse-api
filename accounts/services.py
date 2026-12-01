"""User administration. Every change runs in one transaction with the target row locked.

Rules:
- Admins can create users and assign only the AUDITOR or TECHNICIAN role.
- Admin accounts are provisioned by seeding. Through the API, an admin can change only their
  own password and name. No one can change an admin's role or deactivate an admin account.
- Removing access means `is_active=False`, never deleting the row, so movement history keeps
  its user. Deactivating a user or resetting their password revokes all their refresh tokens.
  An access token stops working on the next request after deactivation. After a password
  reset it stays valid until it expires (at most 15 minutes).
"""
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from accounts.models import User
from core.exceptions import ApiError, Conflict


def _protected():
    return ApiError(
        "admin_account_protected",
        "Admin accounts cannot be modified this way.",
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _lock(user_id):
    return User.objects.select_for_update().get(pk=user_id)


def revoke_refresh_tokens(user):
    """Blacklist every refresh token issued to `user`."""
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def create_user(*, username, password, role, first_name="", last_name=""):
    if role not in (User.Role.AUDITOR, User.Role.TECHNICIAN):
        raise _protected()
    try:
        with transaction.atomic():
            user = User(username=username, role=role, first_name=first_name, last_name=last_name)
            user.set_password(password)
            user.save()
    except IntegrityError:
        # A concurrent request created the same (case-insensitive) username.
        raise Conflict(
            "username_taken",
            "A user with this username already exists.",
            field_errors={"username": ["A user with this username already exists."]},
        )
    return user


@transaction.atomic
def update_user(*, actor, user_id, **changes):
    user = _lock(user_id)
    if user.is_admin_role and ("role" in changes or user.pk != actor.pk):
        raise _protected()
    for field in ("role", "first_name", "last_name"):
        if field in changes:
            setattr(user, field, changes[field])
    user.save()
    return user


@transaction.atomic
def set_password(*, actor, user_id, password):
    user = _lock(user_id)
    if user.is_admin_role and user.pk != actor.pk:
        raise _protected()
    user.set_password(password)
    user.save(update_fields=["password"])
    revoke_refresh_tokens(user)
    return user


@transaction.atomic
def deactivate_user(*, actor, user_id):
    user = _lock(user_id)
    if user.pk == actor.pk:
        raise Conflict("cannot_deactivate_self", "You cannot remove your own access.")
    if user.is_admin_role:
        raise _protected()
    if user.is_active:
        user.is_active = False
        user.save(update_fields=["is_active"])
    revoke_refresh_tokens(user)
    return user


@transaction.atomic
def reactivate_user(*, actor, user_id):
    user = _lock(user_id)
    if user.is_admin_role and user.pk != actor.pk:
        raise _protected()
    if not user.is_active:
        user.is_active = True
        user.save(update_fields=["is_active"])
    return user
