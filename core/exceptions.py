"""Uniform error responses.

Every error body has the shape:
    {"code": "<snake_case>", "detail": "<human message>", "field_errors": {"<field>": ["<msg>", ...]}}
"""
import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


class ApiError(exceptions.APIException):
    """A domain error raised by services, with a stable error code."""

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code, detail, status_code=None, field_errors=None):
        super().__init__(detail=detail, code=code)
        self.error_code = code
        self.field_errors = field_errors or {}
        if status_code is not None:
            self.status_code = status_code


class Conflict(ApiError):
    """The request is valid but conflicts with the current warehouse state."""

    status_code = status.HTTP_409_CONFLICT


def error_body(code, detail, field_errors=None):
    return {"code": code, "detail": str(detail), "field_errors": field_errors or {}}


def flatten_errors(detail, prefix=""):
    """Turn DRF's nested error structure into {"field" | "parent.child": [messages]}."""
    out = {}
    if isinstance(detail, dict):
        for key, value in detail.items():
            out.update(flatten_errors(value, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(detail, list):
        if all(not isinstance(item, (dict, list)) for item in detail):
            if detail:
                out[prefix or "non_field_errors"] = [str(item) for item in detail]
        else:
            for index, item in enumerate(detail):
                out.update(flatten_errors(item, f"{prefix}.{index}" if prefix else str(index)))
    else:
        out[prefix or "non_field_errors"] = [str(detail)]
    return out


def _validation_body(exc):
    field_errors = flatten_errors(exc.detail)
    non_field = field_errors.get("non_field_errors")
    detail = non_field[0] if non_field else "Invalid input."
    return error_body("validation_error", detail, field_errors)


def _generic_body(exc):
    detail = exc.detail
    code = None
    if isinstance(detail, dict):
        # simplejwt's InvalidToken: {"detail": ..., "code": "token_not_valid", "messages": [...]}
        code = detail.get("code")
        detail = detail.get("detail", "Request failed.")
    elif isinstance(detail, list):
        detail = detail[0] if detail else "Request failed."
    code = code or getattr(detail, "code", None) or exc.default_code
    return error_body(str(code), detail)


def api_exception_handler(exc, context):
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = drf_exception_handler(exc, context)
    if response is None:
        # Not an API exception: log it and return a generic 500 without internals.
        logger.exception("Unhandled error in API view", exc_info=exc)
        return Response(
            error_body("server_error", "An unexpected error occurred."),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, ApiError):
        response.data = error_body(exc.error_code, exc.detail, exc.field_errors)
    elif isinstance(exc, exceptions.ValidationError):
        response.data = _validation_body(exc)
    else:
        response.data = _generic_body(exc)
    return response
