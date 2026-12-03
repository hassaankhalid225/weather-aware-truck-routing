"""Open-Meteo hourly forecasts, deduplicated on a lat/lon grid and cached per day.

* Points are snapped to a 0.1° grid cell (about 7 miles), so nearby checkpoints share a
  forecast and repeated trips reuse the cache.
* One HTTP call fetches up to ``CHUNK`` locations (comma-separated lat/lon lists);
  chunks run in parallel.
* The cache stores 24 hourly samples per (cell, UTC date) for ``WEATHER_CACHE_TTL_S``.
* Rain per hour = ``rain`` + ``showers`` (Open-Meteo splits large-scale and convective
  rain). Precipitation values are totals for the hour *ending* at the timestamp.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache

from trips.domain import LatLon, WeatherSample
from trips.providers.http import ProviderError, request_json

log = logging.getLogger(__name__)

GRID_DEG = 0.1
CHUNK = 100
MAX_PARALLEL = 4
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"

Cell = tuple[float, float]
DaySeries = tuple[WeatherSample, ...]  # 24 samples, 00:00..23:00 UTC


def snap(point: LatLon, grid: float = GRID_DEG) -> Cell:
    return (round(round(point.lat / grid) * grid, 4), round(round(point.lon / grid) * grid, 4))


def floor_hour(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def nearest_hour(moment: datetime) -> datetime:
    return floor_hour(moment + timedelta(minutes=30))


def _num(values: list[Any] | None, i: int) -> float:
    if not values or i >= len(values) or values[i] is None:
        return 0.0
    return float(values[i])


class OpenMeteoClient:
    def __init__(self, url: str | None = None):
        self.url = url or settings.TRIPS["OPEN_METEO_URL"]

    def fetch(
        self, cells: Sequence[Cell], start: date, end: date
    ) -> dict[Cell, dict[date, DaySeries]]:
        """Hourly data for each cell for every UTC day in [start, end]."""
        params = {
            "latitude": ",".join(f"{c[0]:.4f}" for c in cells),
            "longitude": ",".join(f"{c[1]:.4f}" for c in cells),
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        payload = request_json("Open-Meteo", "GET", self.url, params=params)
        items = payload if isinstance(payload, list) else [payload]
        if len(items) != len(cells):
            raise ProviderError("Open-Meteo", "returned a different number of locations")
        return {cell: self.parse(item) for cell, item in zip(cells, items, strict=True)}

    @staticmethod
    def parse(item: dict[str, Any]) -> dict[date, DaySeries]:
        hourly = item.get("hourly") or {}
        times = hourly.get("time") or []
        days: dict[date, list[WeatherSample]] = {}
        for i, stamp in enumerate(times):
            moment = datetime.fromisoformat(stamp)
            sample = WeatherSample(
                wind_mph=_num(hourly.get("wind_speed_10m"), i),
                gust_mph=_num(hourly.get("wind_gusts_10m"), i),
                rain_in_hr=_num(hourly.get("rain"), i) + _num(hourly.get("showers"), i),
                snow_in_hr=_num(hourly.get("snowfall"), i),
            )
            days.setdefault(moment.date(), []).append(sample)
        return {d: tuple(s) for d, s in days.items() if len(s) == 24}


class WeatherService:
    """Looks up hourly weather for many points at once, hitting the API only for gaps."""

    def __init__(self, client: OpenMeteoClient | None = None, ttl: int | None = None):
        self.client = client or OpenMeteoClient()
        self.ttl = ttl if ttl is not None else settings.TRIPS["WEATHER_CACHE_TTL_S"]

    @staticmethod
    def _key(cell: Cell, day: date) -> str:
        return f"wx:v1:{cell[0]:.4f}:{cell[1]:.4f}:{day.isoformat()}"

    def _days(
        self, cells: Iterable[Cell], start: date, end: date
    ) -> dict[Cell, dict[date, DaySeries]]:
        cells = list(dict.fromkeys(cells))
        span = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        keys = {(c, d): self._key(c, d) for c in cells for d in span}
        cached = cache.get_many(list(keys.values()))
        result: dict[Cell, dict[date, DaySeries]] = {c: {} for c in cells}
        missing: list[Cell] = []
        for c in cells:
            for d in span:
                hit = cached.get(keys[(c, d)])
                if hit is None:
                    missing.append(c)
                    break
                result[c][d] = hit

        if missing:
            chunks = [missing[i : i + CHUNK] for i in range(0, len(missing), CHUNK)]
            with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(chunks))) as pool:
                fetched_chunks = list(
                    pool.map(lambda ch: self.client.fetch(ch, start, end), chunks)
                )
            to_cache: dict[str, DaySeries] = {}
            for fetched in fetched_chunks:
                for cell, days in fetched.items():
                    result[cell] = days
                    for d, series in days.items():
                        to_cache[self._key(cell, d)] = series
            cache.set_many(to_cache, timeout=self.ttl)
            log.info(
                "weather: %d cells fetched, %d from cache", len(missing), len(cells) - len(missing)
            )
        return result

    def _lookup(self, data: dict[date, DaySeries], hour: datetime) -> WeatherSample | None:
        series = data.get(hour.date())
        return series[hour.hour] if series else None

    def at_times(
        self, requests: Sequence[tuple[LatLon, datetime]]
    ) -> list[tuple[WeatherSample | None, datetime]]:
        """Weather at each (point, moment), using the forecast hour nearest the moment."""
        if not requests:
            return []
        hours = [nearest_hour(t) for _, t in requests]
        cells = [snap(p) for p, _ in requests]
        data = self._days(cells, min(hours).date(), max(hours).date())
        return [(self._lookup(data[c], h), h) for c, h in zip(cells, hours, strict=True)]

    def hourly_grid(
        self, points: Sequence[LatLon], first_hour: datetime, hours: int
    ) -> list[list[WeatherSample | None]]:
        """``[hour][point]`` samples for ``hours`` consecutive hours from ``first_hour``."""
        first_hour = floor_hour(first_hour)
        last = first_hour + timedelta(hours=hours - 1)
        cells = [snap(p) for p in points]
        data = self._days(cells, first_hour.date(), last.date())
        grid = []
        for h in range(hours):
            moment = first_hour + timedelta(hours=h)
            grid.append([self._lookup(data[c], moment) for c in cells])
        return grid
