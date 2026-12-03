"""Get three distinct route options.

Valhalla (truck) usually returns one or two alternates. To fill the gap we ask for
detours through "via" points pushed sideways from the straight origin→destination line
(the middle first, then the thirds, on both sides). Candidates that mostly overlap an
already chosen route, or that are far slower than the fastest one, are dropped.

The public Valhalla server caps the straight-line length of a request (~930 mi). When a
detour can't fit under that cap even with a smaller sideways offset, the detour is asked
from the fallback router (OSRM) instead, and its times are scaled by the truck/car time
ratio measured on the direct origin→destination route so all options stay comparable.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace

from trips.domain import LatLon, RouteGeometry
from trips.providers.http import ProviderError
from trips.providers.routing import Router, fits
from trips.services.geo import (
    bearing_deg,
    destination_point,
    haversine_miles,
    point_at_fraction,
    resample,
)

log = logging.getLogger(__name__)

TARGET_ROUTES = 3
OVERLAP_DUPLICATE = 0.85  # share of a candidate lying on an existing route
MAX_SLOWDOWN = 1.6  # detours slower than 1.6x the fastest route are not useful options
SAMPLE_STEP_MILES = 1.0
NEAR_CELL_DEG = 0.01  # ~0.7 mile spatial-hash cells for overlap checks
MIN_OFFSET_MILES = 5.0


def detour_offset_miles(straight_miles: float) -> float:
    """How far to push a via point sideways: 12% of the trip, kept between 8 and 60 mi."""
    return max(8.0, min(60.0, 0.12 * straight_miles))


def via_point(
    origin: LatLon, destination: LatLon, fraction: float, side: int, offset: float
) -> LatLon:
    anchor = point_at_fraction(origin, destination, fraction)
    heading = bearing_deg(origin, destination)
    return destination_point(anchor, (heading + side) % 360, offset)


def via_candidates(origin: LatLon, destination: LatLon) -> list[tuple[float, int, float]]:
    """(fraction along the trip, side ±90°, sideways offset) for each detour, in try order."""
    offset = detour_offset_miles(haversine_miles(origin, destination))
    return [(f, side, offset) for f in (0.5, 1 / 3, 2 / 3) for side in (90, -90)]


def fit_waypoints(
    router: Router, origin: LatLon, destination: LatLon, fraction: float, side: int, offset: float
) -> list[LatLon] | None:
    """Detour waypoints that respect the router's distance cap (shrinking the offset)."""
    while offset >= MIN_OFFSET_MILES:
        wps = [origin, via_point(origin, destination, fraction, side, offset), destination]
        if fits(router, wps):
            return wps
        offset *= 0.7
    return None


def _cells(route: RouteGeometry) -> set[tuple[int, int]]:
    pts = resample(route.points, route.cum_miles, SAMPLE_STEP_MILES)
    return {(round(p.lat / NEAR_CELL_DEG), round(p.lon / NEAR_CELL_DEG)) for p in pts}


def overlap(candidate: RouteGeometry, existing: RouteGeometry) -> float:
    """Share of the candidate's length that runs within ~1 mile of ``existing``."""
    mine = resample(candidate.points, candidate.cum_miles, SAMPLE_STEP_MILES)
    theirs = _cells(existing)
    near = 0
    for p in mine:
        ci, cj = round(p.lat / NEAR_CELL_DEG), round(p.lon / NEAR_CELL_DEG)
        if any((ci + di, cj + dj) in theirs for di in (-1, 0, 1) for dj in (-1, 0, 1)):
            near += 1
    return near / len(mine) if mine else 1.0


def pick_distinct(
    candidates: Sequence[RouteGeometry], limit: int = TARGET_ROUTES
) -> list[RouteGeometry]:
    """Greedy: fastest first, then each next-fastest that is not a near-duplicate."""
    if not candidates:
        return []
    ordered = sorted(candidates, key=lambda r: r.duration_seconds)
    fastest = ordered[0].duration_seconds
    chosen: list[RouteGeometry] = []
    for cand in ordered:
        if chosen and cand.duration_seconds > fastest * MAX_SLOWDOWN:
            continue
        if all(overlap(cand, kept) < OVERLAP_DUPLICATE for kept in chosen):
            chosen.append(cand)
        if len(chosen) == limit:
            break
    return chosen


def scale_times(route: RouteGeometry, factor: float) -> RouteGeometry:
    return replace(route, cum_seconds=[s * factor for s in route.cum_seconds])


@dataclass
class RouteSearch:
    routes: list[RouteGeometry]
    notes: list[str] = field(default_factory=list)


class RouteFinder:
    def __init__(self, primary: Router, fallback: Router):
        self.primary = primary
        self.fallback = fallback
        self._use_primary = True
        self._calibration: float | None = None
        self._lock = threading.Lock()

    def _direct(self, origin: LatLon, destination: LatLon, load_lb: float, notes: list[str]):
        if fits(self.primary, [origin, destination]):
            try:
                return self.primary.route([origin, destination], alternates=2, load_lb=load_lb)
            except ProviderError as exc:
                log.warning("primary router failed, using fallback: %s", exc)
                notes.append(
                    "The truck router is unavailable right now, so routes come from a car "
                    "router (OSRM): times may be optimistic and truck restrictions are not applied."
                )
        else:
            notes.append(
                f"Trips longer than ~{self.primary.max_path_miles:.0f} straight-line miles exceed "
                "the free truck router's limit, so routes come from a car router (OSRM); "
                "truck restrictions are not applied."
            )
        self._use_primary = False
        self._calibration = 1.0  # every route is a car route, nothing to calibrate against
        return self.fallback.route([origin, destination], alternates=2, load_lb=load_lb)

    def _calibration_factor(
        self, origin: LatLon, destination: LatLon, truck_fastest: float
    ) -> float:
        """Truck/car time ratio on the direct route, used to scale fallback detours."""
        with self._lock:
            if self._calibration is not None:
                return self._calibration
            try:
                car = self.fallback.route([origin, destination], alternates=0)
                car_fastest = min(r.duration_seconds for r in car)
                self._calibration = truck_fastest / car_fastest if car_fastest > 0 else 1.0
            except ProviderError:
                self._calibration = 1.0
            return self._calibration

    def _detour(self, plan, origin, destination, load_lb, truck_fastest) -> list[RouteGeometry]:
        fraction, side, offset = plan
        try:
            if self._use_primary:
                wps = fit_waypoints(self.primary, origin, destination, fraction, side, offset)
                if wps is not None:
                    return self.primary.route(wps, alternates=0, load_lb=load_lb)
            wps = [origin, via_point(origin, destination, fraction, side, offset), destination]
            factor = self._calibration_factor(origin, destination, truck_fastest)
            return [scale_times(r, factor) for r in self.fallback.route(wps, alternates=0)]
        except ProviderError as exc:  # one failed detour must not sink the whole request
            log.info("detour skipped: %s", exc)
            return []

    def find(self, origin: LatLon, destination: LatLon, load_lb: float) -> RouteSearch:
        """Up to three distinct routes. Raises ProviderError if no route exists at all."""
        notes: list[str] = []
        candidates = list(self._direct(origin, destination, load_lb, notes))
        chosen = pick_distinct(candidates)
        truck_fastest = chosen[0].duration_seconds if chosen else 0.0
        plans = via_candidates(origin, destination)
        # Try detours in pairs (both sides of one anchor) in parallel until we have three.
        for i in range(0, len(plans), 2):
            if len(chosen) >= TARGET_ROUTES:
                break
            batch = plans[i : i + 2]
            with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                for routes in pool.map(
                    lambda p: self._detour(p, origin, destination, load_lb, truck_fastest), batch
                ):
                    candidates.extend(routes)
            chosen = pick_distinct(candidates)
        if any(r.provider != (chosen[0].provider if chosen else "") for r in chosen):
            notes.append(
                "Some alternates exceed the truck router's distance limit and come from OSRM; "
                "their times are scaled to truck speeds using the direct route."
            )
        if len(chosen) < TARGET_ROUTES:
            notes.append(
                f"Only {len(chosen)} distinct route(s) were found between these points; "
                "showing every option."
            )
        return RouteSearch(chosen, notes)
