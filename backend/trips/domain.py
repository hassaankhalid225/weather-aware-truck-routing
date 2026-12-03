"""Plain data types shared by providers and services (no Django, no I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum


class RiskLevel(IntEnum):
    """Ordered so that ``max()`` gives the worst level."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()

    @property
    def key(self) -> str:
        return self.name.lower()


@dataclass(frozen=True)
class LatLon:
    lat: float
    lon: float


@dataclass
class RouteGeometry:
    """A drivable route as returned by a routing provider.

    ``points`` is the full-resolution polyline. ``cum_miles`` and ``cum_seconds``
    have one entry per point: distance and driving time from the origin.
    """

    points: list[LatLon]
    cum_miles: list[float]
    cum_seconds: list[float]
    provider: str
    road_names: list[str] = field(default_factory=list)

    @property
    def distance_miles(self) -> float:
        return self.cum_miles[-1] if self.cum_miles else 0.0

    @property
    def duration_seconds(self) -> float:
        return self.cum_seconds[-1] if self.cum_seconds else 0.0


@dataclass(frozen=True)
class WeatherSample:
    """Hourly conditions at one place and time (imperial units)."""

    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class RiskAssessment:
    level: RiskLevel
    wind_level: RiskLevel
    rain_level: RiskLevel
    snow_level: RiskLevel
    reasons: tuple[str, ...]


@dataclass
class Checkpoint:
    index: int
    mile: float
    point: LatLon
    eta: datetime
    weather: WeatherSample | None = None
    forecast_time: datetime | None = None
    risk: RiskAssessment | None = None
