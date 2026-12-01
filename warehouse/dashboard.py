"""Auditor dashboard endpoints (auditor and admin only, read-only)."""
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin
from warehouse import reports
from warehouse.models import StockMovement
from warehouse.serializers import MovementSerializer, normalize_location

MAX_HISTORY_DAYS = 31


def movements_queryset():
    return StockMovement.objects.select_related("pallet", "location", "performed_by")


class SummaryView(APIView):
    """GET current occupancy, stock by product, longest-stored pallets, movement counts
    and the 10 most recent movements."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        data = reports.dashboard_summary()
        data["recent_movements"] = MovementSerializer(movements_queryset()[:10], many=True).data
        return Response(data)


class HistoryQuery(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=MAX_HISTORY_DAYS, default=7)


class HistoryView(APIView):
    """GET ?days=7 (1-31): daily occupied/free storage, oldest first, ending today (UTC)."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        query = HistoryQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(reports.occupancy_history(query.validated_data["days"]))


class MovementQuery(serializers.Serializer):
    kind = serializers.ChoiceField(choices=StockMovement.Kind.choices, required=False)
    location = serializers.CharField(required=False, max_length=8)

    def validate_location(self, value):
        return normalize_location(value)


class MovementPagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 500


class MovementListView(ListAPIView):
    """GET the load/unload log, newest first. Filters: kind=LOAD|UNLOAD, location=B2."""

    permission_classes = [IsAuditorOrAdmin]
    serializer_class = MovementSerializer
    pagination_class = MovementPagination

    def get_queryset(self):
        query = MovementQuery(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        qs = movements_queryset()
        if "kind" in query.validated_data:
            qs = qs.filter(kind=query.validated_data["kind"])
        if "location" in query.validated_data:
            qs = qs.filter(location__code=query.validated_data["location"])
        return qs
