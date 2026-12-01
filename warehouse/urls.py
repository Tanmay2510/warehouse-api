from django.urls import path

from warehouse import views

urlpatterns = [
    path("warehouse/map/", views.WarehouseMapView.as_view(), name="warehouse-map"),
    path("locations/<str:code>/", views.LocationDetailView.as_view(), name="location-detail"),
    path("pallets/", views.PalletListView.as_view(), name="pallet-list"),
    path("pallets/<int:pk>/", views.PalletDetailView.as_view(), name="pallet-detail"),
    path("shuttle/", views.ShuttleView.as_view(), name="shuttle"),
]
