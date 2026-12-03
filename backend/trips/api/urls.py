from django.urls import path

from trips.api import views

urlpatterns = [
    path("health", views.health, name="health"),
    path("geocode", views.geocode, name="geocode"),
    path("routes", views.plan_routes, name="routes"),
    path("heatmap", views.heatmap, name="heatmap"),
]
