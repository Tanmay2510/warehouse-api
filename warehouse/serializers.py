import re
import unicodedata

from rest_framework import serializers

from core.serializers import StrictFieldsMixin
from warehouse.models import COLUMNS, TRANSFER_POINT, Location, Pallet, Shuttle, StockMovement

LOCATION_RE = re.compile(rf"^[{COLUMNS}][1-5]$")
PALLET_NUMBER_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]*$")
BARCODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_QUANTITY = 100_000


def normalize_location(value):
    code = value.strip().upper()
    if not LOCATION_RE.match(code):
        raise serializers.ValidationError("Enter a location from A1 to E5, e.g. B2.")
    return code


class LoadSerializer(StrictFieldsMixin, serializers.Serializer):
    """Input for the Load dialog. Strings are trimmed; pallet numbers are upper-cased so
    "p-001" and "P-001" are the same pallet."""

    pallet_number = serializers.CharField(max_length=32)
    barcode = serializers.CharField(max_length=64)
    product_name = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    location = serializers.CharField(max_length=8)

    def validate_pallet_number(self, value):
        value = value.strip().upper()
        if not PALLET_NUMBER_RE.match(value):
            raise serializers.ValidationError(
                "Use letters, digits, '.', '_' or '-' (starting with a letter or digit)."
            )
        return value

    def validate_barcode(self, value):
        value = value.strip()
        if not BARCODE_RE.match(value):
            raise serializers.ValidationError(
                "Use letters, digits, '.', '_' or '-' (starting with a letter or digit)."
            )
        return value

    def validate_product_name(self, value):
        value = " ".join(value.split())  # trim and collapse internal whitespace
        if any(unicodedata.category(ch) == "Cc" for ch in value):
            raise serializers.ValidationError("Control characters are not allowed.")
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_location(self, value):
        code = normalize_location(value)
        if code == TRANSFER_POINT:
            raise serializers.ValidationError(
                "A1 is the transfer point; choose a storage location (B1–E5 or A2–A5)."
            )
        return code


class UnloadSerializer(StrictFieldsMixin, serializers.Serializer):
    """Input for Unload. `pallet_id` is the pallet the user saw at that location;
    if a different pallet is there now, the request is rejected instead of
    unloading something the user did not choose."""

    location = serializers.CharField(max_length=8)
    pallet_id = serializers.IntegerField(min_value=1)

    def validate_location(self, value):
        code = normalize_location(value)
        if code == TRANSFER_POINT:
            raise serializers.ValidationError("A1 is the transfer point and never holds stock.")
        return code


class MovementSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code")
    pallet_id = serializers.IntegerField(source="pallet.id")
    pallet_number = serializers.CharField(source="pallet.pallet_number")
    product_name = serializers.CharField(source="pallet.product_name")
    quantity = serializers.IntegerField(source="pallet.quantity")
    performed_by = serializers.CharField(source="performed_by.username", default=None)

    class Meta:
        model = StockMovement
        fields = [
            "id", "kind", "occurred_at", "location", "pallet_id", "pallet_number",
            "product_name", "quantity", "performed_by",
        ]


class PalletSummarySerializer(serializers.ModelSerializer):
    """Compact pallet info embedded in each map cell."""

    class Meta:
        model = Pallet
        fields = ["id", "pallet_number", "barcode", "product_name", "quantity", "loaded_at"]


class PalletDetailSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code", default=None)
    status = serializers.SerializerMethodField()
    loaded_by = serializers.CharField(source="loaded_by.username", default=None)
    unloaded_by = serializers.CharField(source="unloaded_by.username", default=None)

    class Meta:
        model = Pallet
        fields = [
            "id", "pallet_number", "barcode", "product_name", "quantity", "location", "status",
            "loaded_at", "loaded_by", "unloaded_at", "unloaded_by",
        ]

    def get_status(self, pallet):
        return "IN_STOCK" if pallet.in_stock else "UNLOADED"


class LocationSerializer(serializers.ModelSerializer):
    kind = serializers.CharField()
    is_occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "kind", "is_occupied", "pallet"]

    @staticmethod
    def _pallet(location):
        # `pallets` is prefetched. Only in-stock pallets have a location, so it holds 0 or 1 rows.
        pallets = list(location.pallets.all())
        return pallets[0] if pallets else None

    def get_is_occupied(self, location):
        return self._pallet(location) is not None

    def get_pallet(self, location):
        pallet = self._pallet(location)
        return PalletSummarySerializer(pallet).data if pallet else None


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_pct", "updated_at"]
