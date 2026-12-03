"""Weather heatmap over the trip corridor for hours 0-48 after departure.

The corridor is a regular lat/lon lattice (roughly square cells) covering everything
within ``half_width`` miles of any route. The cell size grows until the lattice fits
in ``MAX_POINTS`` so one Open-Meteo pass stays fast. All 49 hourly frames go back in
a single response; the browser animates them without refetching.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from trips.domain import LatLon
from trips.providers.weather import WeatherService, floor_hour
from trips.services import risk
from trips.services.geo import cumulative_miles, resample

HOURS = 49  # 0..48 inclusive
# Open-Meteo bills each location as one API call (free tier: ~600/min), so the grid
# stays small; the browser's bilinear upscaling keeps it smooth on screen.
MAX_POINTS = 150
MIN_CELL_MILES = 7.0  # ~ the 0.1° weather grid; finer cells would just repeat data
MILES_PER_DEG_LAT = 69.0


@dataclass(frozen=True)
class Corridor:
    points: list[LatLon]
    cell_miles: float
    lat_step: float
    lon_step: float


def corridor_half_width(longest_miles: float) -> float:
    return max(12.0, min(45.0, 0.05 * longest_miles))


def _lattice(samples: Sequence[LatLon], half_width: float, cell: float, lat0: float) -> Corridor:
    lat_step = cell / MILES_PER_DEG_LAT
    lon_step = cell / (MILES_PER_DEG_LAT * max(0.2, math.cos(math.radians(lat0))))
    reach = math.ceil(half_width / cell)
    cells: set[tuple[int, int]] = set()
    for p in samples:
        ci, cj = round(p.lat / lat_step), round(p.lon / lon_step)
        for di in range(-reach, reach + 1):
            for dj in range(-reach, reach + 1):
                if (di * di + dj * dj) * cell * cell <= half_width * half_width + 1e-9:
                    cells.add((ci + di, cj + dj))
    points = [LatLon(i * lat_step, j * lon_step) for i, j in sorted(cells)]
    return Corridor(points, cell, lat_step, lon_step)


def build_corridor(traces: Sequence[Sequence[LatLon]], max_points: int = MAX_POINTS) -> Corridor:
    lengths = [cumulative_miles(t)[-1] if len(t) > 1 else 0.0 for t in traces]
    half_width = corridor_half_width(max(lengths, default=0.0))
    all_pts = [p for t in traces for p in t]
    lat0 = sum(p.lat for p in all_pts) / len(all_pts)
    # Start from the area of a single corridor (routes mostly overlap) and grow the cell
    # until the lattice fits the point budget.
    area = max(lengths, default=0.0) * 2 * half_width + math.pi * half_width**2
    cell = max(MIN_CELL_MILES, math.sqrt(area / max_points))
    while True:
        samples = [
            p for t in traces if len(t) > 1 for p in resample(t, cumulative_miles(t), cell / 2)
        ] or all_pts
        corridor = _lattice(samples, half_width, cell, lat0)
        if len(corridor.points) <= max_points:
            return corridor
        cell *= 1.08


def build_heatmap(
    weather: WeatherService,
    traces: Sequence[Sequence[LatLon]],
    departure: datetime,
    load_lb: float,
) -> dict[str, Any]:
    corridor = build_corridor(traces)
    start = floor_hour(departure)
    grid = weather.hourly_grid(corridor.points, start, HOURS)

    wind, gust, rain, snow, level = [], [], [], [], []
    for frame in grid:
        wind.append([None if s is None else round(s.wind_mph, 1) for s in frame])
        gust.append([None if s is None else round(s.gust_mph, 1) for s in frame])
        rain.append([None if s is None else round(s.rain_in_hr, 3) for s in frame])
        snow.append([None if s is None else round(s.snow_in_hr, 3) for s in frame])
        level.append([None if s is None else int(risk.assess(s, load_lb).level) for s in frame])

    return {
        "start": start.isoformat().replace("+00:00", "Z"),
        "hours": HOURS,
        "cell_miles": round(corridor.cell_miles, 2),
        "lat_step": corridor.lat_step,
        "lon_step": corridor.lon_step,
        "points": [[round(p.lat, 4), round(p.lon, 4)] for p in corridor.points],
        "frames": {"risk": level, "wind": wind, "gust": gust, "rain": rain, "snow": snow},
        "thresholds": risk.thresholds_payload(),
    }
