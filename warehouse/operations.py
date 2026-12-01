"""Stock operation endpoints (technician and admin only)."""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsTechnicianOrAdmin
from warehouse import services
from warehouse.serializers import (
    LoadSerializer,
    MovementSerializer,
    PalletDetailSerializer,
    UnloadSerializer,
)


def operation_response(pallet, movement, http_status):
    return Response(
        {
            "pallet": PalletDetailSerializer(pallet).data,
            "movement": MovementSerializer(movement).data,
            "summary": services.occupancy(),
        },
        status=http_status,
    )


class LoadView(APIView):
    """POST {pallet_number, barcode, product_name, quantity, location} -> 201."""

    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet, movement = services.load_pallet(actor=request.user, **serializer.validated_data)
        return operation_response(pallet, movement, status.HTTP_201_CREATED)


class UnloadView(APIView):
    """POST {location, pallet_id} -> 200."""

    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = UnloadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet, movement = services.unload_pallet(actor=request.user, **serializer.validated_data)
        return operation_response(pallet, movement, status.HTTP_200_OK)
