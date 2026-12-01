from rest_framework import serializers

from warehouse.models import Location, Pallet, Shuttle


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
