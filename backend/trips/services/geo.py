"""Small geometry helpers on a spherical Earth (good enough at road scale)."""

from __future__ import annotations

import math
from collections.abc import Sequence

from trips.domain import LatLon

EARTH_RADIUS_MI = 3958.7613


def haversine_miles(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative_miles(points: Sequence[LatLon]) -> list[float]:
    total = 0.0
    out = [0.0] * len(points)
    for i in range(1, len(points)):
        total += haversine_miles(points[i - 1], points[i])
        out[i] = total
    return out


def interpolate(a: LatLon, b: LatLon, t: float) -> LatLon:
    """Linear interpolation; fine for the short segments of a road polyline."""
    return LatLon(a.lat + (b.lat - a.lat) * t, a.lon + (b.lon - a.lon) * t)


def bearing_deg(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlon = math.radians(b.lon - a.lon)
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def destination_point(start: LatLon, bearing: float, miles: float) -> LatLon:
    """Point reached by travelling ``miles`` from ``start`` on initial ``bearing``."""
    d = miles / EARTH_RADIUS_MI
    br = math.radians(bearing)
    lat1, lon1 = math.radians(start.lat), math.radians(start.lon)
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(br))
    lon2 = lon1 + math.atan2(
        math.sin(br) * math.sin(d) * math.cos(lat1), math.cos(d) - math.sin(lat1) * math.sin(lat2)
    )
    return LatLon(math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def point_at_fraction(a: LatLon, b: LatLon, fraction: float) -> LatLon:
    """Point ``fraction`` of the way along the great circle from ``a`` to ``b``."""
    return destination_point(a, bearing_deg(a, b), haversine_miles(a, b) * fraction)


def decode_polyline(encoded: str, precision: int = 6) -> list[LatLon]:
    """Decode a Google-style encoded polyline (Valhalla uses precision 6)."""
    factor = 10**precision
    points: list[LatLon] = []
    index = lat = lon = 0
    length = len(encoded)
    while index < length:
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append(LatLon(lat / factor, lon / factor))
    return points


def simplify(points: Sequence[LatLon], tolerance_deg: float) -> list[LatLon]:
    """Douglas-Peucker simplification (iterative, so long routes don't recurse deeply)."""
    n = len(points)
    if n <= 2:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg * tolerance_deg
    while stack:
        start, end = stack.pop()
        a, b = points[start], points[end]
        scale = math.cos(math.radians((a.lat + b.lat) / 2))
        ax, ay, bx, by = a.lon * scale, a.lat, b.lon * scale, b.lat
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        worst, worst_d2 = -1, tol2
        for i in range(start + 1, end):
            px, py = points[i].lon * scale, points[i].lat
            if seg2 == 0:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                d2 = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d2 > worst_d2:
                worst, worst_d2 = i, d2
        if worst != -1:
            keep[worst] = True
            stack.append((start, worst))
            stack.append((worst, end))
    return [p for p, k in zip(points, keep, strict=True) if k]


def resample(points: Sequence[LatLon], cum: Sequence[float], step_miles: float) -> list[LatLon]:
    """Points every ``step_miles`` along a polyline (always includes both ends)."""
    if not points:
        return []
    out = [points[0]]
    target = step_miles
    j = 1
    total = cum[-1]
    while target < total:
        while cum[j] < target:
            j += 1
        seg = cum[j] - cum[j - 1]
        t = 0.0 if seg == 0 else (target - cum[j - 1]) / seg
        out.append(interpolate(points[j - 1], points[j], t))
        target += step_miles
    out.append(points[-1])
    return out


def simplify_indices(points: Sequence[LatLon], tolerance_deg: float) -> list[int]:
    """Like :func:`simplify` but returns the indices of the kept points."""
    tagged = [LatLon(p.lat, p.lon) for p in points]
    kept = simplify(tagged, tolerance_deg)
    ids = {id(p): i for i, p in enumerate(tagged)}
    return [ids[id(p)] for p in kept]
