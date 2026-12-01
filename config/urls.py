from django.contrib import admin
from django.urls import path

from core import views as core_views

urlpatterns = [
    path("health/", core_views.health, name="health"),
    path("admin/", admin.site.urls),
]

handler404 = "core.views.not_found"
handler500 = "core.views.server_error"
