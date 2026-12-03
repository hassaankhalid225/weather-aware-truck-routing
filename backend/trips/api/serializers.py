"""Request validation. All limits live here so the UI can show precise messages."""

from __future__ import annotations

from datetime import UTC, timedelta

from django.utils import timezone as dj_tz
from rest_framework import serializers

from trips.domain import LatLon
from trips.services.geo import haversine_miles

MAX_LOAD_LB = 80_000  # US federal gross limit; heavier needs permits we don't model
MAX_DEPARTURE_AHEAD = timedelta(hours=72)  # keeps trip + 48 h heatmap inside the forecast
DEPARTURE_GRACE = timedelta(hours=1)  # allow "now" with a little clock skew / form delay
MIN_TRIP_MILES = 1.0
INTERVALS = (10, 25, 50)


class PlaceSerializer(serializers.Serializer):
    """Either coordinates (from autocomplete) or free text that we geocode."""

    lat = serializers.FloatField(required=False, min_value=-90, max_value=90)
    lon = serializers.FloatField(required=False, min_value=-180, max_value=180)
    label = serializers.CharField(required=False, allow_blank=True, max_length=200)
    query = serializers.CharField(required=False, allow_blank=True, max_length=200)

    def validate(self, attrs):
        has_coords = attrs.get("lat") is not None and attrs.get("lon") is not None
        if not has_coords and not (attrs.get("query") or "").strip():
            raise serializers.ValidationError("Enter a place or pick one from the list.")
        return attrs


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def validate_departure(value):
    value = _aware(value)
    now = dj_tz.now()
    if value < now - DEPARTURE_GRACE:
        raise serializers.ValidationError("Departure can't be in the past.")
    if value > now + MAX_DEPARTURE_AHEAD:
        raise serializers.ValidationError(
            "Departure must be within the next 72 hours so the whole trip and the 48-hour "
            "heatmap stay inside the weather forecast."
        )
    return value


class TripSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = serializers.DateTimeField(validators=[validate_departure])
    load_lb = serializers.FloatField(
        min_value=1,
        max_value=MAX_LOAD_LB,
        error_messages={
            "min_value": "Load weight must be more than 0 lb.",
            "max_value": f"Load weight can't exceed {MAX_LOAD_LB:,} lb.",
        },
    )
    interval_miles = serializers.ChoiceField(choices=INTERVALS, default=25)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if all(p.get("lat") is not None for p in (o, d)):
            gap = haversine_miles(LatLon(o["lat"], o["lon"]), LatLon(d["lat"], d["lon"]))
            if gap < MIN_TRIP_MILES:
                raise serializers.ValidationError(
                    {"destination": "Origin and destination are the same place."}
                )
        elif (o.get("query") or "").strip().lower() == (d.get("query") or "").strip().lower():
            raise serializers.ValidationError(
                {"destination": "Origin and destination are the same place."}
            )
        return attrs


class LatLonPair(serializers.ListField):
    child = serializers.FloatField()

    def to_internal_value(self, data):
        values = super().to_internal_value(data)
        if len(values) != 2 or not (-90 <= values[0] <= 90 and -180 <= values[1] <= 180):
            raise serializers.ValidationError("Each point must be [lat, lon].")
        return LatLon(values[0], values[1])


class HeatmapSerializer(serializers.Serializer):
    traces = serializers.ListField(
        child=serializers.ListField(child=LatLonPair(), min_length=2, max_length=2000),
        min_length=1,
        max_length=3,
    )
    departure = serializers.DateTimeField(validators=[validate_departure])
    load_lb = serializers.FloatField(min_value=1, max_value=MAX_LOAD_LB)
