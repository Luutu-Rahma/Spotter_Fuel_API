from django.urls import path
from .views import route_fuel_view

urlpatterns = [
    path("route-fuel/", route_fuel_view, name="route-fuel"),
]