"""Read endpoints, open to every authenticated role (admin, auditor, technician)."""
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from warehouse.models import COLUMNS, ROWS, STORAGE_CAPACITY, TRANSFER_POINT, Location, Pallet, Shuttle
from warehouse.serializers import (
    LocationSerializer,
    PalletDetailSerializer,
    ShuttleSerializer,
)


def locations_with_pallets():
    return Location.objects.prefetch_related(
        Prefetch("pallets", queryset=Pallet.objects.select_related("loaded_by"))
    )


class WarehouseMapView(APIView):
    """GET the whole 5x5 floor in one response; the UI polls this endpoint."""

    def get(self, request):
        locations = LocationSerializer(locations_with_pallets(), many=True).data
        occupied = sum(1 for loc in locations if loc["kind"] == "STORAGE" and loc["is_occupied"])
        return Response({
            "as_of": timezone.now(),
            "columns": list(COLUMNS),
            "rows": list(ROWS),
            "transfer_point": TRANSFER_POINT,
            "storage_capacity": STORAGE_CAPACITY,
            "occupied": occupied,
            "free": STORAGE_CAPACITY - occupied,
            "locations": locations,
        })


class LocationDetailView(APIView):
    """GET one location (case-insensitive code, e.g. b2) with full details of its pallet, if any."""

    def get(self, request, code):
        location = get_object_or_404(locations_with_pallets(), code=code.upper())
        data = LocationSerializer(location).data
        pallet = location.pallets.first() if data["is_occupied"] else None
        data["pallet"] = PalletDetailSerializer(pallet).data if pallet else None
        return Response(data)


class PalletListQuery(serializers.Serializer):
    status = serializers.ChoiceField(choices=["in_stock", "unloaded", "all"], default="in_stock")
    q = serializers.CharField(required=False, allow_blank=True, max_length=120)


class PalletPagination(LimitOffsetPagination):
    default_limit = 100
    max_limit = 500


class PalletListView(ListAPIView):
    """GET pallets for inspection.

    Query parameters: `status` = in_stock (default), unloaded or all; `q` searches the
    pallet number, barcode and product name; `limit` / `offset` paginate.
    """

    serializer_class = PalletDetailSerializer
    pagination_class = PalletPagination

    def get_queryset(self):
        params = PalletListQuery(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        qs = Pallet.objects.select_related("location", "loaded_by", "unloaded_by")
        status = params.validated_data["status"]
        if status == "in_stock":
            qs = qs.filter(Pallet.IN_STOCK)
        elif status == "unloaded":
            qs = qs.exclude(Pallet.IN_STOCK)
        term = params.validated_data.get("q", "").strip()
        if term:
            qs = qs.filter(
                Q(pallet_number__icontains=term)
                | Q(barcode__icontains=term)
                | Q(product_name__icontains=term)
            )
        return qs


class PalletDetailView(RetrieveAPIView):
    serializer_class = PalletDetailSerializer
    queryset = Pallet.objects.select_related("location", "loaded_by", "unloaded_by")


class ShuttleView(APIView):
    """GET the warehouse's single shuttle."""

    def get(self, request):
        shuttle = Shuttle.objects.order_by("identifier").first()
        if shuttle is None:
            raise NotFound("No shuttle is configured.")
        return Response(ShuttleSerializer(shuttle).data)
