from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from accounts import services
from accounts.models import User
from accounts.permissions import IsAdmin
from accounts.serializers import (
    LoginSerializer,
    SetPasswordSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


class LoginView(TokenObtainPairView):
    """POST {username, password} -> {access, refresh, user}."""

    serializer_class = LoginSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class MeView(APIView):
    """GET the authenticated user's profile and role (any role)."""

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserViewSet(viewsets.GenericViewSet):
    """User administration (admin only). Supports list, retrieve, create, PATCH
    and the set-password, deactivate and reactivate actions. PUT and DELETE are not
    supported; access is removed by deactivating the user."""

    queryset = User.objects.order_by("username")
    serializer_class = UserSerializer
    permission_classes = [IsAdmin]

    def list(self, request):
        return Response(UserSerializer(self.get_queryset(), many=True).data)

    def retrieve(self, request, pk=None):
        return Response(UserSerializer(self.get_object()).data)

    def create(self, request):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.create_user(**serializer.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        target = self.get_object()
        serializer = UserUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.update_user(actor=request.user, user_id=target.pk, **serializer.validated_data)
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        target = self.get_object()
        serializer = SetPasswordSerializer(data=request.data, context={"target_user": target})
        serializer.is_valid(raise_exception=True)
        services.set_password(actor=request.user, user_id=target.pk, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        target = self.get_object()
        user = services.deactivate_user(actor=request.user, user_id=target.pk)
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        target = self.get_object()
        user = services.reactivate_user(actor=request.user, user_id=target.pk)
        return Response(UserSerializer(user).data)
