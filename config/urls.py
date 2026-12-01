from django.contrib import admin
from django.urls import include, path

from core import views as core_views

urlpatterns = [
    path("", core_views.index, name="index"),
    path("health/", core_views.health, name="health"),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
    path("admin/", admin.site.urls),
]

handler404 = "core.views.not_found"
handler500 = "core.views.server_error"
