"""Routing providers. Each returns full-resolution routes with per-point ETAs.

* Valhalla (truck costing) is the primary router: it understands truck weight and
  restrictions. Per-point times come from its maneuvers: each maneuver's time is spread
  over its shape points in proportion to distance.
* OSRM (car profile) is the fallback. Its per-segment duration annotations give
  per-point times directly.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from itertools import pairwise
from typing import Any, Protocol

from django.conf import settings

from trips.domain import LatLon, RouteGeometry
from trips.providers.http import ProviderError, request_json
from trips.services.geo import cumulative_miles, decode_polyline, haversine_miles

LB_PER_TONNE = 2204.62
# Typical empty tractor + 53 ft trailer. Valhalla wants gross weight, not load weight.
TARE_WEIGHT_LB = 35_000


def path_miles(waypoints: Sequence[LatLon]) -> float:
    """Straight-line length of a waypoint chain (what server distance limits check)."""
    return sum(haversine_miles(a, b) for a, b in pairwise(waypoints))


def fits(router: Router, waypoints: Sequence[LatLon]) -> bool:
    return router.max_path_miles is None or path_miles(waypoints) <= router.max_path_miles


class Router(Protocol):
    name: str
    #: Longest straight-line path (sum over waypoint hops) the server accepts, or None.
    max_path_miles: float | None

    def route(
        self, waypoints: Sequence[LatLon], *, alternates: int, load_lb: float
    ) -> list[RouteGeometry]: ...


def _top_road_names(weighted: Counter[str], limit: int = 3) -> list[str]:
    """Most-used road names, preferring numbered highways (I-80, US 6...)."""
    names = [name for name, _ in weighted.most_common()]
    numbered = [n for n in names if any(ch.isdigit() for ch in n)]
    return (numbered or names)[:limit]


class ValhallaRouter:
    name = "valhalla"
    # The public server rejects requests whose waypoint-to-waypoint distance sums
    # past 1,500 km ("error_code 154"). Keep a small safety margin.
    max_path_miles = 925.0

    def __init__(self, url: str | None = None):
        self.url = url or settings.TRIPS["VALHALLA_URL"]

    def build_request(
        self, waypoints: Sequence[LatLon], alternates: int, load_lb: float
    ) -> dict[str, Any]:
        locations = []
        for i, p in enumerate(waypoints):
            is_end = i in (0, len(waypoints) - 1)
            locations.append({"lat": p.lat, "lon": p.lon, "type": "break" if is_end else "through"})
        body: dict[str, Any] = {
            "locations": locations,
            "costing": "truck",
            "costing_options": {
                "truck": {"weight": round((TARE_WEIGHT_LB + load_lb) / LB_PER_TONNE, 2)}
            },
            "units": "miles",
            "directions_type": "maneuvers",
        }
        # Valhalla only computes alternates for plain origin -> destination requests.
        if alternates and len(waypoints) == 2:
            body["alternates"] = alternates
        return body

    def route(
        self, waypoints: Sequence[LatLon], *, alternates: int = 0, load_lb: float = 0
    ) -> list[RouteGeometry]:
        payload = request_json(
            "Valhalla", "POST", self.url, json=self.build_request(waypoints, alternates, load_lb)
        )
        trips = [payload["trip"]] + [alt["trip"] for alt in payload.get("alternates", [])]
        return [self.parse_trip(trip) for trip in trips]

    @staticmethod
    def parse_trip(trip: dict[str, Any]) -> RouteGeometry:
        points: list[LatLon] = []
        seconds: list[float] = []
        names: Counter[str] = Counter()
        clock = 0.0
        for leg in trip["legs"]:
            shape = decode_polyline(leg["shape"], precision=6)
            leg_cum = cumulative_miles(shape)
            leg_secs = [0.0] * len(shape)
            for m in leg["maneuvers"]:
                b, e = m["begin_shape_index"], m["end_shape_index"]
                span = leg_cum[e] - leg_cum[b]
                t0 = leg_secs[b]
                for k in range(b + 1, e + 1):
                    frac = (leg_cum[k] - leg_cum[b]) / span if span > 0 else 1.0
                    leg_secs[k] = t0 + frac * float(m.get("time", 0.0))
                for street in m.get("street_names", []) or []:
                    names[street] += float(m.get("length", 0.0))
            # Legs share their boundary point; drop the duplicate.
            start = 1 if points else 0
            points.extend(shape[start:])
            seconds.extend(clock + s for s in leg_secs[start:])
            clock = seconds[-1]
        if len(points) < 2:
            raise ProviderError("Valhalla", "returned an empty route")
        return RouteGeometry(
            points=points,
            cum_miles=cumulative_miles(points),
            cum_seconds=seconds,
            provider="valhalla",
            road_names=_top_road_names(names),
        )


class OsrmRouter:
    name = "osrm"
    max_path_miles = None

    def __init__(self, url: str | None = None):
        self.url = url or settings.TRIPS["OSRM_URL"]

    def route(
        self, waypoints: Sequence[LatLon], *, alternates: int = 0, load_lb: float = 0
    ) -> list[RouteGeometry]:
        coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in waypoints)
        params = {
            "overview": "full",
            "geometries": "geojson",
            "annotations": "duration,distance",
            "steps": "false",
        }
        if alternates and len(waypoints) == 2:
            params["alternatives"] = str(alternates)
        payload = request_json("OSRM", "GET", f"{self.url}/{coords}", params=params)
        if payload.get("code") != "Ok":
            raise ProviderError("OSRM", payload.get("message") or payload.get("code", "no route"))
        return [self.parse_route(r) for r in payload["routes"]]

    @staticmethod
    def parse_route(route: dict[str, Any]) -> RouteGeometry:
        points = [LatLon(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
        if len(points) < 2:
            raise ProviderError("OSRM", "returned an empty route")
        cum = cumulative_miles(points)
        durations: list[float] = []
        for leg in route.get("legs", []):
            durations.extend(leg.get("annotation", {}).get("duration", []))
        if len(durations) == len(points) - 1:
            seconds = [0.0]
            for d in durations:
                seconds.append(seconds[-1] + d)
        else:
            # Annotation length mismatch: spread total time evenly by distance.
            total = float(route["duration"])
            seconds = [total * c / cum[-1] if cum[-1] else 0.0 for c in cum]
        names: Counter[str] = Counter()
        for leg in route.get("legs", []):
            for part in str(leg.get("summary", "")).split(","):
                if part.strip():
                    names[part.strip()] += float(leg.get("distance", 0))
        return RouteGeometry(
            points=points,
            cum_miles=cum,
            cum_seconds=seconds,
            provider="osrm",
            road_names=_top_road_names(names),
        )
