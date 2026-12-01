import pytest
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView
from rest_framework.response import Response

from core.exceptions import ApiError, Conflict, api_exception_handler

SHAPE = {"code", "detail", "field_errors"}


def handle(exc):
    return api_exception_handler(exc, {})


def test_field_validation_error_is_flattened():
    resp = handle(exceptions.ValidationError({"quantity": ["Must be positive."],
                                              "pallet": {"barcode": ["Required."]}}))
    assert resp.status_code == 400
    assert set(resp.data) == SHAPE
    assert resp.data["code"] == "validation_error"
    assert resp.data["detail"] == "Invalid input."
    assert resp.data["field_errors"] == {
        "quantity": ["Must be positive."],
        "pallet.barcode": ["Required."],
    }


def test_non_field_validation_error_becomes_detail():
    resp = handle(exceptions.ValidationError("Destination must be a storage location."))
    assert resp.data["detail"] == "Destination must be a storage location."
    assert resp.data["field_errors"] == {
        "non_field_errors": ["Destination must be a storage location."]
    }


def test_domain_conflict_keeps_its_code():
    resp = handle(Conflict("location_occupied", "B2 already holds a pallet.",
                           field_errors={"location": ["Occupied."]}))
    assert resp.status_code == 409
    assert resp.data == {
        "code": "location_occupied",
        "detail": "B2 already holds a pallet.",
        "field_errors": {"location": ["Occupied."]},
    }


def test_api_error_custom_status():
    resp = handle(ApiError("gone", "Gone.", status_code=410))
    assert resp.status_code == 410
    assert resp.data["code"] == "gone"


@pytest.mark.parametrize("exc, status, code", [
    (Http404(), 404, "not_found"),
    (DjangoPermissionDenied(), 403, "permission_denied"),
    (exceptions.NotAuthenticated(), 401, "not_authenticated"),
    (exceptions.MethodNotAllowed("DELETE"), 405, "method_not_allowed"),
])
def test_standard_exceptions(exc, status, code):
    resp = handle(exc)
    assert resp.status_code == status
    assert set(resp.data) == SHAPE
    assert resp.data["code"] == code
    assert resp.data["field_errors"] == {}


def test_unexpected_exception_returns_generic_500_without_internals():
    resp = handle(RuntimeError("secret internal detail"))
    assert resp.status_code == 500
    assert resp.data["code"] == "server_error"
    assert "secret" not in resp.data["detail"]


class ProtectedView(APIView):
    def get(self, request):
        return Response({"ok": True})


def test_protected_endpoint_without_token_returns_401_shape():
    request = APIRequestFactory().get("/x/")
    resp = ProtectedView.as_view()(request)
    assert resp.status_code == 401
    assert resp.data["code"] == "not_authenticated"
    assert resp["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.django_db
def test_protected_endpoint_with_bad_token_reports_token_not_valid():
    request = APIRequestFactory().get("/x/", HTTP_AUTHORIZATION="Bearer not-a-jwt")
    resp = ProtectedView.as_view()(request)
    assert resp.status_code == 401
    assert resp.data["code"] == "token_not_valid"
    assert set(resp.data) == SHAPE
