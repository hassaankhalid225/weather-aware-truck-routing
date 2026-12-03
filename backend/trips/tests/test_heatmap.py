from datetime import UTC, datetime

from trips.domain import LatLon, WeatherSample
from trips.services.geo import haversine_miles
from trips.services.heatmap import HOURS, build_corridor, build_heatmap
from trips.tests.factories import FakeWeather, straight_route


def test_corridor_respects_cap_and_covers_route():
    route = straight_route(miles=900, n=300)
    trace = route.points[::10]
    corridor = build_corridor([trace], max_points=200)
    assert 0 < len(corridor.points) <= 200
    # every point on the route has a lattice point within one cell
    for p in trace:
        nearest = min(haversine_miles(p, q) for q in corridor.points)
        assert nearest <= corridor.cell_miles


def test_heatmap_has_all_hours_and_applies_load_rules():
    trace = straight_route(miles=100).points[::10]
    windy = FakeWeather(lambda p, t: WeatherSample(47, 60, 0, 0))
    depart = datetime(2026, 12, 5, 6, 40, tzinfo=UTC)

    heavy = build_heatmap(windy, [trace], depart, load_lb=35_000)
    light = build_heatmap(windy, [trace], depart, load_lb=20_000)

    assert heavy["start"] == "2026-12-05T06:00:00Z"
    n = len(heavy["points"])
    for layer in ("risk", "wind", "gust", "rain", "snow"):
        assert len(heavy["frames"][layer]) == HOURS
        assert all(len(frame) == n for frame in heavy["frames"][layer])
    assert set(heavy["frames"]["risk"][0]) == {4}  # 47 mph + 35,000 lb -> No Travel
    assert set(light["frames"]["risk"][0]) == {3}  # same wind, lighter load -> Severe
    assert heavy["frames"]["wind"][0][0] == 47


def test_heatmap_marks_missing_forecast_as_null():
    trace = [LatLon(40, -100), LatLon(40, -99)]
    empty = FakeWeather(lambda p, t: None)
    result = build_heatmap(empty, [trace], datetime(2026, 12, 5, tzinfo=UTC), 1)
    assert result["frames"]["risk"][0][0] is None
