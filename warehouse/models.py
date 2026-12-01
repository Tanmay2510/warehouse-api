"""Warehouse domain.

- `Location`: the 25 fixed grid cells. A1 is the transfer point and the other 24 are storage.
- `Pallet`: one stay of a pallet in the warehouse. It is in stock while `location` is set.
  Unloading clears `location` and sets `unloaded_at`, but keeps the row for inspection and
  history. Loading the same physical pallet number again later creates a new row.
- `StockMovement`: an append-only log of LOAD and UNLOAD events. Occupancy history is
  replayed from it.
- `Shuttle`: the single shuttle's display state, stored in the database.

Workflow invariants that the database can check are constraints here. Rules it can't check
(for example "never store a pallet at A1") are enforced in `warehouse/services.py`.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

COLUMNS = "ABCDE"
ROWS = range(1, 6)
TRANSFER_POINT = "A1"
STORAGE_CAPACITY = len(COLUMNS) * len(ROWS) - 1  # 24


class Location(models.Model):
    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]
        constraints = [
            models.UniqueConstraint(fields=["column", "row"], name="location_cell_unique"),
            models.CheckConstraint(condition=Q(column__in=list(COLUMNS)), name="location_column_valid"),
            models.CheckConstraint(condition=Q(row__gte=1, row__lte=5), name="location_row_valid"),
            # Exactly one transfer point can exist, and it must be A1.
            models.UniqueConstraint(
                fields=["is_transfer_point"],
                condition=Q(is_transfer_point=True),
                name="single_transfer_point",
            ),
            models.CheckConstraint(
                condition=Q(is_transfer_point=False) | Q(code=TRANSFER_POINT),
                name="transfer_point_is_a1",
            ),
        ]

    def __str__(self):
        return self.code

    @property
    def kind(self):
        return "TRANSFER" if self.is_transfer_point else "STORAGE"


class Pallet(models.Model):
    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.PROTECT, related_name="pallets"
    )
    loaded_at = models.DateTimeField()
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    IN_STOCK = Q(location__isnull=False)

    class Meta:
        ordering = ["-loaded_at", "-id"]
        constraints = [
            # A storage location holds one pallet.
            models.UniqueConstraint(
                fields=["location"], condition=Q(location__isnull=False), name="one_pallet_per_location"
            ),
            # The same pallet / barcode cannot be in stock twice.
            models.UniqueConstraint(
                fields=["pallet_number"], condition=Q(location__isnull=False),
                name="pallet_number_unique_in_stock",
            ),
            models.UniqueConstraint(
                fields=["barcode"], condition=Q(location__isnull=False), name="barcode_unique_in_stock"
            ),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="pallet_quantity_positive"),
            # Either in stock (location, no unload time) or unloaded (no location, unload time).
            models.CheckConstraint(
                condition=(
                    Q(location__isnull=False, unloaded_at__isnull=True)
                    | Q(location__isnull=True, unloaded_at__isnull=False)
                ),
                name="pallet_state_consistent",
            ),
        ]
        indexes = [models.Index(fields=["pallet_number"]), models.Index(fields=["barcode"])]

    def __str__(self):
        return f"{self.pallet_number} @ {self.location or 'out'}"

    @property
    def in_stock(self):
        return self.location_id is not None


class StockMovement(models.Model):
    class Kind(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, related_name="movements")
    # The storage location the pallet went into (LOAD) or came out of (UNLOAD).
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    occurred_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["LOAD", "UNLOAD"]), name="movement_kind_valid"),
            # A pallet stay has at most one LOAD and one UNLOAD.
            models.UniqueConstraint(fields=["pallet", "kind"], name="movement_once_per_kind"),
        ]

    def __str__(self):
        return f"{self.kind} {self.pallet.pallet_number} {self.location.code}"


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        CHARGING = "CHARGING", "Charging"
        ERROR = "ERROR", "Error"
        OFFLINE = "OFFLINE", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)
    battery_pct = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["identifier"]
        constraints = [
            models.CheckConstraint(condition=Q(battery_pct__lte=100), name="shuttle_battery_range"),
            models.CheckConstraint(
                condition=Q(status__in=["IDLE", "BUSY", "CHARGING", "ERROR", "OFFLINE"]),
                name="shuttle_status_valid",
            ),
        ]

    def __str__(self):
        return self.identifier
