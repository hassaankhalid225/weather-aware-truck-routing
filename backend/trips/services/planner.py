"""Plan a trip end to end: routes -> checkpoints -> weather -> risk -> recommendation."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

from trips.domain import Checkpoint, LatLon, RiskAssessment, RiskLevel, RouteGeometry
from trips.providers.routing import OsrmRouter, Router, ValhallaRouter
from trips.providers.weather import WeatherService
from trips.services import risk
from trips.services.alternatives import RouteFinder
from trips.services.checkpoints import build_checkpoints
from trips.services.geo import resample, simplify_indices
from trips.services.recommendation import RouteScore, explain, rank, score_route

log = logging.getLogger(__name__)

ROUTE_IDS = "ABC"
DISPLAY_TOLERANCE_DEG = 0.0004  # ~40 m; keeps the map line faithful but light
TRACE_STEP_MILES = 5.0  # coarse route outline the client sends back for the heatmap


@dataclass(frozen=True)
class TripRequest:
    origin: LatLon
    destination: LatLon
    departure: datetime
    load_lb: float
    interval_miles: int


@dataclass
class PlannedRoute:
    route_id: str
    geometry: RouteGeometry
    checkpoints: list[Checkpoint]
    score: RouteScore | None = None


@dataclass
class TripPlan:
    routes: list[PlannedRoute]
    ranking: list[RouteScore]
    reason: str
    warnings: list[str] = field(default_factory=list)


class TripPlanner:
    def __init__(
        self,
        primary: Router | None = None,
        fallback: Router | None = None,
        weather: WeatherService | None = None,
    ):
        self.primary = primary or ValhallaRouter()
        self.fallback = fallback or OsrmRouter()
        self.weather = weather or WeatherService()

    def plan(self, req: TripRequest) -> TripPlan:
        search = RouteFinder(self.primary, self.fallback).find(
            req.origin, req.destination, req.load_lb
        )
        warnings = list(search.notes)
        geometries = sorted(search.routes, key=lambda r: r.duration_seconds)
        planned = [
            PlannedRoute(
                ROUTE_IDS[i], geo, build_checkpoints(geo, req.interval_miles, req.departure)
            )
            for i, geo in enumerate(geometries)
        ]

        # One weather lookup for every checkpoint on every route.
        all_cps = [cp for r in planned for cp in r.checkpoints]
        samples = self.weather.at_times([(cp.point, cp.eta) for cp in all_cps])
        missing = 0
        for cp, (sample, hour) in zip(all_cps, samples, strict=True):
            cp.forecast_time = hour
            cp.weather = sample
            if sample is None:
                missing += 1
                cp.risk = None
            else:
                cp.risk = risk.assess(sample, req.load_lb)
        if missing:
            warnings.append(
                f"No forecast for {missing} checkpoint(s) (beyond the forecast horizon); "
                "they are scored as Low."
            )
            for cp in all_cps:
                if cp.risk is None:
                    cp.risk = RiskAssessment(
                        RiskLevel.LOW,
                        RiskLevel.LOW,
                        RiskLevel.LOW,
                        RiskLevel.LOW,
                        ("No forecast available for this time",),
                    )

        for r in planned:
            r.score = score_route(
                r.route_id, r.checkpoints, r.geometry.duration_seconds, r.geometry.distance_miles
            )
        ranking = rank([r.score for r in planned if r.score])
        return TripPlan(planned, ranking, explain(ranking), warnings)


# ---- Serialization -------------------------------------------------------------------


def _ll(p: LatLon) -> list[float]:
    return [round(p.lat, 5), round(p.lon, 5)]


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat().replace("+00:00", "Z") if moment else None


def risk_segments(route: PlannedRoute) -> list[dict[str, Any]]:
    """Map polyline split at checkpoints; each piece carries the stretch's risk level."""
    geo = route.geometry
    keep = simplify_indices(geo.points, DISPLAY_TOLERANCE_DEG)
    cps = route.checkpoints
    segments = []
    k = 0  # pointer into kept indices
    for a, b in pairwise(cps):
        path = [_ll(a.point)]
        while k < len(keep) and geo.cum_miles[keep[k]] <= a.mile:
            k += 1
        while k < len(keep) and geo.cum_miles[keep[k]] < b.mile:
            path.append(_ll(geo.points[keep[k]]))
            k += 1
        path.append(_ll(b.point))
        level = max(a.risk.level, b.risk.level) if a.risk and b.risk else RiskLevel.LOW
        segments.append(
            {
                "from": a.index,
                "to": b.index,
                "level": level.key,
                "miles": round(b.mile - a.mile, 2),
                "path": path,
            }
        )
    return segments


def _checkpoint(cp: Checkpoint) -> dict[str, Any]:
    w = cp.weather
    r = cp.risk
    return {
        "index": cp.index,
        "mile": round(cp.mile, 1),
        "lat": round(cp.point.lat, 5),
        "lon": round(cp.point.lon, 5),
        "eta": _iso(cp.eta),
        "forecast_time": _iso(cp.forecast_time),
        "weather": None
        if w is None
        else {
            "wind_mph": round(w.wind_mph, 1),
            "gust_mph": round(w.gust_mph, 1),
            "rain_in_hr": round(w.rain_in_hr, 3),
            "snow_in_hr": round(w.snow_in_hr, 3),
        },
        "level": r.level.key if r else "low",
        "levels": None
        if r is None
        else {
            "wind": r.wind_level.key,
            "rain": r.rain_level.key,
            "snow": r.snow_level.key,
        },
        "reasons": list(r.reasons) if r else [],
    }


def serialize_plan(plan: TripPlan, req: TripRequest) -> dict[str, Any]:
    order = {s.route_id: i for i, s in enumerate(plan.ranking)}
    best = plan.ranking[0].route_id if plan.ranking else None
    routes = []
    for r in plan.routes:
        s = r.score
        assert s is not None
        geo = r.geometry
        routes.append(
            {
                "id": r.route_id,
                "provider": geo.provider,
                "via": geo.road_names,
                "distance_miles": round(geo.distance_miles, 1),
                "duration_seconds": round(geo.duration_seconds),
                "arrival": _iso(req.departure + timedelta(seconds=geo.duration_seconds)),
                "rank": order[r.route_id] + 1,
                "recommended": r.route_id == best,
                "miles_by_level": {lvl.key: round(m, 1) for lvl, m in s.miles_by_level.items()},
                "average_risk": round(s.average_risk, 3),
                "worst_level": max(
                    (cp.risk.level for cp in r.checkpoints if cp.risk), default=RiskLevel.LOW
                ).key,
                "checkpoints": [_checkpoint(cp) for cp in r.checkpoints],
                "segments": risk_segments(r),
                "trace": [_ll(p) for p in resample(geo.points, geo.cum_miles, TRACE_STEP_MILES)],
            }
        )
    return {
        "request": {
            "origin": _ll(req.origin),
            "destination": _ll(req.destination),
            "departure": _iso(req.departure),
            "load_lb": req.load_lb,
            "interval_miles": req.interval_miles,
        },
        "routes": routes,
        "recommendation": {
            "route_id": best,
            "reason": plan.reason,
            "order": [s.route_id for s in plan.ranking],
        },
        "warnings": plan.warnings,
        "thresholds": risk.thresholds_payload(),
    }
