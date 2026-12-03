import pytest

from trips.domain import LatLon
from trips.services.alternatives import RouteFinder, overlap, pick_distinct, via_candidates
from trips.services.geo import haversine_miles
from trips.tests.factories import FakeRouter, straight_route

ORIGIN = LatLon(40.0, -100.0)


def _detour(mph=48.0, provider="valhalla"):
    """Detour router: bulge the route toward the via point's latitude."""

    def fn(waypoints):
        return [
            straight_route(
                ORIGIN, mph=mph, lat_shift=waypoints[1].lat - ORIGIN.lat, provider=provider
            )
        ]

    return fn


def test_overlap_identical_and_disjoint():
    a = straight_route()
    assert overlap(a, a) == 1.0
    assert overlap(straight_route(lat_shift=1.0), a) < 0.2


def test_pick_distinct_drops_duplicates_and_slow_routes():
    fast = straight_route(mph=60)
    dup = straight_route(mph=55)
    north = straight_route(mph=50, lat_shift=0.6)
    crawl = straight_route(mph=20, lat_shift=-0.6)  # 3x slower: not a useful option
    chosen = pick_distinct([crawl, north, dup, fast])
    assert chosen == [fast, north]


def test_via_candidates_are_sideways_of_the_trip():
    d = LatLon(40.0, -98.0)
    plans = via_candidates(ORIGIN, d)
    assert len(plans) == 6
    fraction, side, offset = plans[0]
    assert (fraction, side) == (0.5, 90)
    assert 8 <= offset <= 60


def test_finder_fills_to_three_routes_with_detours():
    base = straight_route(ORIGIN)
    primary = FakeRouter(direct=[base], detour=_detour())
    result = RouteFinder(primary, FakeRouter("osrm")).find(ORIGIN, base.points[-1], 30_000)
    assert len(result.routes) == 3
    assert result.routes[0] is base
    assert {r.provider for r in result.routes} == {"valhalla"}
    assert len(primary.calls) == 3  # direct + one pair of mid-point detours
    assert result.notes == []


def test_finder_reports_when_only_duplicates_exist():
    base = straight_route(ORIGIN)
    primary = FakeRouter(direct=[base], detour=lambda wps: [straight_route(ORIGIN, mph=49)])
    result = RouteFinder(primary, FakeRouter("osrm")).find(ORIGIN, base.points[-1], 30_000)
    assert len(result.routes) == 1
    assert "Only 1 distinct route" in result.notes[-1]


def test_detours_beyond_truck_router_cap_use_calibrated_fallback():
    base = straight_route(ORIGIN, mph=50)  # 2 h
    dest = base.points[-1]
    cap = haversine_miles(ORIGIN, dest) + 0.2  # direct fits; any useful detour does not
    primary = FakeRouter(direct=[base], max_path_miles=cap)
    car_direct = straight_route(ORIGIN, mph=100, provider="osrm")  # car is twice as fast
    fallback = FakeRouter("osrm", direct=[car_direct], detour=_detour(mph=96, provider="osrm"))
    result = RouteFinder(primary, fallback).find(ORIGIN, dest, 30_000)

    assert len(primary.calls) == 1  # only the direct call went to the capped router
    assert len(result.routes) == 3
    detours = [r for r in result.routes if r.provider == "osrm"]
    assert len(detours) == 2
    # 96 mph car detours scaled by the 2x truck/car ratio -> about 48 mph truck time
    for r in detours:
        assert r.distance_miles / (r.duration_seconds / 3600) == pytest.approx(48, rel=0.01)
    assert any("scaled to truck speeds" in n for n in result.notes)


def test_primary_outage_falls_back_to_car_router():
    base = straight_route(ORIGIN, provider="osrm")
    fallback = FakeRouter("osrm", direct=[base], detour=_detour(provider="osrm"))
    result = RouteFinder(FakeRouter(fail=True), fallback).find(ORIGIN, base.points[-1], 1)
    assert len(result.routes) == 3
    assert all(r.provider == "osrm" for r in result.routes)
    assert "truck router is unavailable" in result.notes[0]


def test_long_trip_skips_truck_router():
    base = straight_route(ORIGIN, provider="osrm")
    primary = FakeRouter(max_path_miles=10)
    fallback = FakeRouter("osrm", direct=[base], detour=_detour(provider="osrm"))
    result = RouteFinder(primary, fallback).find(ORIGIN, base.points[-1], 1)
    assert primary.calls == []
    assert "exceed the free truck router's limit" in result.notes[0]
