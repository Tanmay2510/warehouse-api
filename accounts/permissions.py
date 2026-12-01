"""Role-based permissions for the API.

The role is always read from `request.user`, which JWTAuthentication loads from the
database on every request. JWT claims and request input are never trusted for roles,
so a role change or deactivation takes effect on the user's next request.
"""
from rest_framework.permissions import BasePermission

from accounts.models import User


class HasRole(BasePermission):
    allowed_roles: tuple = ()
    message = "Your role does not allow this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in self.allowed_roles
        )


class IsAdmin(HasRole):
    allowed_roles = (User.Role.ADMIN,)


class IsAuditorOrAdmin(HasRole):
    """Dashboard / inspection features."""

    allowed_roles = (User.Role.AUDITOR, User.Role.ADMIN)


class IsTechnicianOrAdmin(HasRole):
    """Stock operations (load / unload)."""

    allowed_roles = (User.Role.TECHNICIAN, User.Role.ADMIN)
