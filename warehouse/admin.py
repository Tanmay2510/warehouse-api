from django.contrib import admin

from warehouse.models import Location, Pallet, Shuttle, StockMovement


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("code", "row", "column", "is_transfer_point")


@admin.register(Pallet)
class PalletAdmin(admin.ModelAdmin):
    list_display = ("pallet_number", "barcode", "product_name", "quantity", "location", "loaded_at", "unloaded_at")
    search_fields = ("pallet_number", "barcode", "product_name")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "kind", "pallet", "location", "performed_by")
    list_filter = ("kind",)


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    list_display = ("identifier", "status", "battery_pct", "updated_at")
