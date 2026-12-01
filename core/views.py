from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.exceptions import error_body


@require_GET
def health(request):
    """Readiness probe: no authentication, succeeds only when the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse(error_body("unavailable", "Database unavailable."), status=503)
    return JsonResponse({"status": "ok"})


# Non-DRF fallbacks (used when DEBUG is False) so even unknown URLs return the uniform shape.
def not_found(request, exception=None):
    return JsonResponse(error_body("not_found", "Not found."), status=404)


def server_error(request):
    return JsonResponse(error_body("server_error", "An unexpected error occurred."), status=500)
