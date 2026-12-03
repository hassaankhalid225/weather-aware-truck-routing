"""Test helpers: synthetic routes, fake routers/weather, polyline encoding."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from trips.domain import Checkpoint, LatLon, RiskAssessment, RiskLevel, RouteGeometry, WeatherSample
from trips.services.geo import cumulative_miles

UTC = UTC
DEPART = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)
HOME = LatLon(40.0, -100.0)
CALM = WeatherSample(wind_mph=5, gust_mph=10, rain_in_hr=0, snow_in_hr=0)


def straight_route(
    start: LatLon = HOME,
    miles: float = 100.0,
    mph: float = 50.0,
    n: int = 101,
    provider: str = "valhalla",
    lat_shift: float = 0.0,
) -> RouteGeometry:
    """Due-east route of ``miles`` at constant ``mph``; optional bulge north in the middle."""
    deg = miles / (69.172 * 0.766)  # rough degrees of longitude at 40°N
    points = []
    for i in range(n):
        f = i / (n - 1)
        bulge = lat_shift * (1 - abs(2 * f - 1))
        points.append(LatLon(start.lat + bulge, start.lon + deg * f))
    cum = cumulative_miles(points)
    secs = [c / mph * 3600 for c in cum]
    return RouteGeometry(points, cum, secs, provider)


def assessed(levels: Sequence[RiskLevel], spacing: float = 10.0) -> list[Checkpoint]:
    """Checkpoints at ``spacing`` miles with the given risk levels."""
    out = []
    for i, level in enumerate(levels):
        cp = Checkpoint(i, i * spacing, LatLon(0, 0), DEPART + timedelta(hours=i))
        cp.risk = RiskAssessment(level, level, RiskLevel.LOW, RiskLevel.LOW, ("test",))
        out.append(cp)
    return out


def encode_polyline(points: Sequence[LatLon], precision: int = 6) -> str:
    factor = 10**precision
    out = []
    prev_lat = prev_lon = 0
    for p in points:
        lat, lon = round(p.lat * factor), round(p.lon * factor)
        for delta in (lat - prev_lat, lon - prev_lon):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lon = lat, lon
    return "".join(out)


class FakeRouter:
    """Returns canned routes; records every waypoint list it was asked for."""

    def __init__(self, name="valhalla", direct=None, detour=None, max_path_miles=None, fail=False):
        self.name = name
        self.max_path_miles = max_path_miles
        self.direct = direct or []
        self.detour = detour  # callable(waypoints) -> list[RouteGeometry]
        self.fail = fail
        self.calls: list[list[LatLon]] = []

    def route(self, waypoints, *, alternates=0, load_lb=0):
        from trips.providers.http import ProviderError

        self.calls.append(list(waypoints))
        if self.fail:
            raise ProviderError(self.name, "down")
        if len(waypoints) == 2:
            return list(self.direct)
        return self.detour(waypoints) if self.detour else []


class FakeWeather:
    """WeatherService stand-in: weather is a function of (point, time)."""

    def __init__(self, fn=None):
        self.fn = fn or (lambda p, t: CALM)

    def at_times(self, requests):
        out = []
        for p, t in requests:
            hour = (t + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
            out.append((self.fn(p, hour), hour))
        return out

    def hourly_grid(self, points, first_hour, hours):
        return [[self.fn(p, first_hour + timedelta(hours=h)) for p in points] for h in range(hours)]
