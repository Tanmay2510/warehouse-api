"""Stock operations. Every state change happens here, inside one transaction.

Locking order, the same for both operations so they can't deadlock:
  1. the shuttle row: there is one shuttle, so stock operations run one at a time;
  2. the target location row;
  3. the pallet row (unload only).
On Postgres these are row locks (SELECT ... FOR UPDATE). On SQLite, `select_for_update` does
nothing, but the connection opens transactions in IMMEDIATE mode, so writers are serialized
anyway. Either way the partial unique constraints on Pallet are the final backstop: an
IntegrityError is turned into the same 409 the pre-checks would have produced.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.exceptions import ApiError, Conflict
from warehouse.models import STORAGE_CAPACITY, Location, Pallet, Shuttle, StockMovement

# The shuttle cannot move pallets in these states.
SHUTTLE_UNAVAILABLE = {Shuttle.Status.ERROR, Shuttle.Status.OFFLINE, Shuttle.Status.CHARGING}


def occupancy():
    occupied = Pallet.objects.filter(Pallet.IN_STOCK).count()
    return {"occupied": occupied, "free": STORAGE_CAPACITY - occupied, "storage_capacity": STORAGE_CAPACITY}


def _lock_shuttle():
    shuttle = Shuttle.objects.select_for_update().order_by("identifier").first()
    if shuttle is None:
        raise Conflict("shuttle_unavailable", "No shuttle is configured.")
    if shuttle.status in SHUTTLE_UNAVAILABLE:
        raise Conflict(
            "shuttle_unavailable",
            f"Shuttle {shuttle.identifier} is {shuttle.get_status_display().lower()}; "
            "stock operations are paused.",
        )
    return shuttle


def _lock_storage_location(code):
    try:
        location = Location.objects.select_for_update().get(code=code)
    except Location.DoesNotExist:
        raise ApiError("invalid_location", f"{code} is not a warehouse location.",
                       field_errors={"location": ["Unknown location."]})
    if location.is_transfer_point:
        raise ApiError("invalid_location", f"{code} is the transfer point, not a storage location.",
                       field_errors={"location": ["Choose a storage location."]})
    return location


def _load_conflicts(location, pallet_number, barcode):
    """Raise the specific 409 for whichever load rule is violated, if any."""
    current = Pallet.objects.filter(location=location).first()
    if current is not None:
        raise Conflict(
            "location_occupied",
            f"{location.code} already holds pallet {current.pallet_number}.",
            field_errors={"location": [f"{location.code} is occupied."]},
        )
    same_number = Pallet.objects.filter(Pallet.IN_STOCK, pallet_number=pallet_number).select_related("location").first()
    if same_number is not None:
        raise Conflict(
            "duplicate_pallet",
            f"Pallet {pallet_number} is already stored at {same_number.location.code}.",
            field_errors={"pallet_number": ["This pallet is already in stock."]},
        )
    same_barcode = Pallet.objects.filter(Pallet.IN_STOCK, barcode=barcode).select_related("location").first()
    if same_barcode is not None:
        raise Conflict(
            "duplicate_barcode",
            f"Barcode {barcode} is already in stock at {same_barcode.location.code}.",
            field_errors={"barcode": ["This barcode is already in stock."]},
        )


@transaction.atomic
def load_pallet(*, actor, pallet_number, barcode, product_name, quantity, location):
    """Palletize at A1, then the shuttle moves the pallet to `location` (a storage code)."""
    _lock_shuttle()
    target = _lock_storage_location(location)
    _load_conflicts(target, pallet_number, barcode)

    now = timezone.now()
    try:
        with transaction.atomic():
            pallet = Pallet.objects.create(
                pallet_number=pallet_number, barcode=barcode, product_name=product_name,
                quantity=quantity, location=target, loaded_at=now, loaded_by=actor,
            )
            movement = StockMovement.objects.create(
                kind=StockMovement.Kind.LOAD, pallet=pallet, location=target,
                performed_by=actor, occurred_at=now,
            )
    except IntegrityError:
        # A concurrent writer got past the pre-checks first; report what it changed.
        _load_conflicts(target, pallet_number, barcode)
        raise Conflict("concurrent_update", "The warehouse changed while saving; refresh and retry.")
    return pallet, movement


@transaction.atomic
def unload_pallet(*, actor, location, pallet_id):
    """The shuttle returns the pallet at `location` to A1, and it leaves stock."""
    _lock_shuttle()
    source = _lock_storage_location(location)
    pallet = Pallet.objects.select_for_update().filter(location=source).first()
    if pallet is None:
        raise Conflict("location_empty", f"{source.code} is already empty.",
                       field_errors={"location": [f"{source.code} is empty."]})
    if pallet.pk != pallet_id:
        raise Conflict(
            "stale_state",
            f"{source.code} now holds pallet {pallet.pallet_number}, not the one you selected. "
            "Refresh the map and try again.",
        )

    now = timezone.now()
    pallet.location = None
    pallet.unloaded_at = now
    pallet.unloaded_by = actor
    pallet.save(update_fields=["location", "unloaded_at", "unloaded_by"])
    movement = StockMovement.objects.create(
        kind=StockMovement.Kind.UNLOAD, pallet=pallet, location=source,
        performed_by=actor, occurred_at=now,
    )
    return pallet, movement
