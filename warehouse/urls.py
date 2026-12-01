from django.urls import path

from warehouse import dashboard, operations, views

urlpatterns = [
    path("warehouse/map/", views.WarehouseMapView.as_view(), name="warehouse-map"),
    path("locations/<str:code>/", views.LocationDetailView.as_view(), name="location-detail"),
    path("pallets/", views.PalletListView.as_view(), name="pallet-list"),
    path("pallets/<int:pk>/", views.PalletDetailView.as_view(), name="pallet-detail"),
    path("shuttle/", views.ShuttleView.as_view(), name="shuttle"),
    path("operations/load/", operations.LoadView.as_view(), name="operation-load"),
    path("operations/unload/", operations.UnloadView.as_view(), name="operation-unload"),
    path("dashboard/summary/", dashboard.SummaryView.as_view(), name="dashboard-summary"),
    path("dashboard/history/", dashboard.HistoryView.as_view(), name="dashboard-history"),
    path("movements/", dashboard.MovementListView.as_view(), name="movement-list"),
]
