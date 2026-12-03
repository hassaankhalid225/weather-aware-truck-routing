import pytest

from trips.domain import LatLon, WeatherSample
from trips.services.planner import TripPlanner, TripRequest, serialize_plan
from trips.tests.factories import CALM, DEPART, FakeRouter, FakeWeather, straight_route

ORIGIN = LatLon(40.0, -100.0)


def _planner(weather_fn):
    base = straight_route(ORIGIN, mph=55)

    def detour(wps):
        return [straight_route(ORIGIN, mph=50, lat_shift=wps[1].lat - ORIGIN.lat)]

    primary = FakeRouter(direct=[base], detour=detour)
    return TripPlanner(primary, FakeRouter("osrm"), FakeWeather(weather_fn)), base.points[-1]


def test_storm_on_fastest_route_moves_recommendation():
    # Severe wind only on the straight (fastest) line: lat ~40.0
    def weather(p, t):
        return WeatherSample(50, 65, 0, 0) if abs(p.lat - 40.0) < 0.02 else CALM

    planner, dest = _planner(weather)
    req = TripRequest(ORIGIN, dest, DEPART, load_lb=20_000, interval_miles=10)
    plan = planner.plan(req)
    assert [r.route_id for r in plan.routes] == ["A", "B", "C"]
    assert plan.ranking[0].route_id != "A"
    assert "fewest Severe miles" in plan.reason


def test_calm_weather_recommends_fastest():
    planner, dest = _planner(lambda p, t: CALM)
    plan = planner.plan(TripRequest(ORIGIN, dest, DEPART, 20_000, 25))
    assert plan.ranking[0].route_id == "A"
    assert "fastest" in plan.reason


def test_serialized_plan_shape():
    planner, dest = _planner(lambda p, t: CALM)
    req = TripRequest(ORIGIN, dest, DEPART, 20_000, 25)
    data = serialize_plan(planner.plan(req), req)
    assert data["recommendation"]["route_id"] == "A"
    route = data["routes"][0]
    assert route["recommended"] is True and route["rank"] == 1
    cps, segs = route["checkpoints"], route["segments"]
    assert len(segs) == len(cps) - 1
    for seg, a, b in zip(segs, cps, cps[1:], strict=False):
        assert seg["path"][0] == [a["lat"], a["lon"]]
        assert seg["path"][-1] == [b["lat"], b["lon"]]
    assert sum(route["miles_by_level"].values()) == pytest.approx(route["distance_miles"], abs=0.2)
    assert cps[0]["eta"] == "2026-12-05T06:00:00Z"
    assert cps[0]["weather"]["wind_mph"] == 5
    assert data["thresholds"]["wind_mph"] == [25, 35, 45, 55]
