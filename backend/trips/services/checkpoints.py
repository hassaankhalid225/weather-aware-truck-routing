"""Place checkpoints along a route and estimate when the truck reaches each one."""

from __future__ import annotations

from bisect import bisect_left
from datetime import datetime, timedelta

from trips.domain import Checkpoint, LatLon, RouteGeometry
from trips.services.geo import interpolate

# A final checkpoint closer than this to the previous one is merged into the destination.
MIN_LAST_GAP_MILES = 0.05


def locate(route: RouteGeometry, mile: float) -> tuple[LatLon, float]:
    """Position and driving seconds at ``mile`` along the route (linear within a segment)."""
    cum = route.cum_miles
    mile = max(0.0, min(mile, cum[-1]))
    j = bisect_left(cum, mile)
    if j == 0:
        return route.points[0], route.cum_seconds[0]
    seg = cum[j] - cum[j - 1]
    t = 0.0 if seg == 0 else (mile - cum[j - 1]) / seg
    seconds = route.cum_seconds[j - 1] + t * (route.cum_seconds[j] - route.cum_seconds[j - 1])
    return interpolate(route.points[j - 1], route.points[j], t), seconds


def checkpoint_miles(total_miles: float, interval_miles: float) -> list[float]:
    """Start, every ``interval_miles``, and the destination."""
    if interval_miles <= 0:
        raise ValueError("interval_miles must be positive")
    miles = [0.0]
    n = 1
    while n * interval_miles < total_miles - MIN_LAST_GAP_MILES:
        miles.append(n * interval_miles)
        n += 1
    if total_miles > 0:
        miles.append(total_miles)
    return miles


def build_checkpoints(
    route: RouteGeometry, interval_miles: float, departure: datetime
) -> list[Checkpoint]:
    checkpoints = []
    for i, mile in enumerate(checkpoint_miles(route.distance_miles, interval_miles)):
        point, seconds = locate(route, mile)
        checkpoints.append(
            Checkpoint(index=i, mile=mile, point=point, eta=departure + timedelta(seconds=seconds))
        )
    return checkpoints
