import pytest

from trips.domain import LatLon
from trips.services.geo import (
    cumulative_miles,
    decode_polyline,
    destination_point,
    haversine_miles,
    resample,
    simplify,
    simplify_indices,
)
from trips.tests.factories import encode_polyline, straight_route


def test_haversine_known_distance():
    # Chicago -> Denver is ~920 miles great-circle
    assert haversine_miles(LatLon(41.8781, -87.6298), LatLon(39.7392, -104.9903)) == pytest.approx(
        920, abs=5
    )


def test_decode_google_reference_polyline():
    # Example from Google's polyline docs (precision 5)
    pts = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", precision=5)
    assert [(p.lat, p.lon) for p in pts] == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_encode_decode_roundtrip_precision6():
    pts = [LatLon(41.878114, -87.629798), LatLon(41.8, -87.7), LatLon(39.739236, -104.990251)]
    assert decode_polyline(encode_polyline(pts)) == pts


def test_destination_point_roundtrip():
    start = LatLon(40, -100)
    end = destination_point(start, 90, 50)
    assert haversine_miles(start, end) == pytest.approx(50, rel=1e-6)


def test_simplify_keeps_ends_and_drops_collinear_points():
    route = straight_route(n=200)
    kept = simplify(route.points, 0.0001)
    assert kept[0] == route.points[0] and kept[-1] == route.points[-1]
    assert len(kept) == 2
    assert simplify_indices(route.points, 0.0001) == [0, 199]


def test_simplify_keeps_corners():
    pts = [LatLon(0, 0), LatLon(0, 1), LatLon(1, 1)]
    assert simplify(pts, 0.01) == pts


def test_resample_spacing():
    route = straight_route(miles=100)
    pts = resample(route.points, route.cum_miles, 10)
    gaps = [b - a for a, b in zip(cumulative_miles(pts), cumulative_miles(pts)[1:], strict=False)]
    assert pts[0] == route.points[0] and pts[-1] == route.points[-1]
    assert len(pts) == int(route.distance_miles // 10) + 2
    assert all(g == pytest.approx(10, abs=0.01) for g in gaps[:-1])
    assert gaps[-1] <= 10
