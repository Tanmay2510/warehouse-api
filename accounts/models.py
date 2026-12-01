from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Application user. API permissions depend only on `role` (read from the DB per request);
    Django's is_staff / is_superuser only govern the built-in /admin/ site."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        AUDITOR = "AUDITOR", "Auditor"
        TECHNICIAN = "TECHNICIAN", "Technician"

    # Least-privilege default: a user created without an explicit role is read-only.
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.AUDITOR)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["ADMIN", "AUDITOR", "TECHNICIAN"]),
                name="user_role_valid",
            ),
            # "Alice" and "alice" must not be two different accounts.
            models.UniqueConstraint(Lower("username"), name="user_username_ci_unique"),
        ]

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_technician_role(self):
        return self.role == self.Role.TECHNICIAN

    @property
    def is_auditor_role(self):
        return self.role == self.Role.AUDITOR
