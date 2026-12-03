from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_GET
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from trips.api.serializers import HeatmapSerializer, TripSerializer
from trips.domain import LatLon
from trips.providers import geocoding
from trips.providers.weather import WeatherService
from trips.services.heatmap import build_heatmap
from trips.services.planner import TripPlanner, TripRequest, serialize_plan


@api_view(["GET"])
def health(request: Request) -> Response:
    return Response({"status": "ok"})


@api_view(["GET"])
def geocode(request: Request) -> Response:
    query = (request.query_params.get("q") or "").strip()
    if len(query) < 2:
        return Response({"results": []})
    if len(query) > 200:
        raise ValidationError({"q": "Search text is too long."})
    return Response({"results": geocoding.search(query)})


def _resolve(place: dict, field: str) -> LatLon:
    if place.get("lat") is not None and place.get("lon") is not None:
        return LatLon(place["lat"], place["lon"])
    matches = geocoding.search(place["query"], limit=1)
    if not matches:
        raise ValidationError({field: f"Couldn't find \"{place['query']}\"."})
    return LatLon(matches[0]["lat"], matches[0]["lon"])


@api_view(["POST"])
def plan_routes(request: Request) -> Response:
    serializer = TripSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    origin = _resolve(data["origin"], "origin")
    destination = _resolve(data["destination"], "destination")
    if origin == destination:
        raise ValidationError({"destination": "Origin and destination are the same place."})
    trip = TripRequest(
        origin=origin,
        destination=destination,
        departure=data["departure"],
        load_lb=data["load_lb"],
        interval_miles=int(data["interval_miles"]),
    )
    plan = TripPlanner().plan(trip)
    if not plan.routes:
        return Response({"error": "No drivable route found."}, status=status.HTTP_404_NOT_FOUND)
    return Response(serialize_plan(plan, trip))


@api_view(["POST"])
def heatmap(request: Request) -> Response:
    serializer = HeatmapSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    return Response(
        build_heatmap(WeatherService(), data["traces"], data["departure"], data["load_lb"])
    )


@require_GET
def spa_index(request) -> HttpResponse:
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        return HttpResponse(
            "Frontend not built. Run `npm run build` in frontend/ or use the Vite dev server.",
            content_type="text/plain",
            status=503,
        )
    return HttpResponse(index.read_text(encoding="utf-8"))
