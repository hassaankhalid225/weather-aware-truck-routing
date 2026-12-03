from datetime import UTC, date, datetime, timedelta

import pytest
import responses
from django.core.cache import cache

from trips.domain import LatLon
from trips.providers import geocoding
from trips.providers.http import ProviderError, request_json
from trips.providers.routing import OsrmRouter, ValhallaRouter, path_miles
from trips.providers.weather import OpenMeteoClient, WeatherService, snap
from trips.tests.factories import encode_polyline

UTC = UTC


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


def test_valhalla_request_uses_truck_weight_and_alternates():
    body = ValhallaRouter("http://x").build_request(
        [LatLon(1, 2), LatLon(3, 4)], alternates=2, load_lb=40_000
    )
    assert body["costing"] == "truck"
    assert body["alternates"] == 2
    assert body["costing_options"]["truck"]["weight"] == pytest.approx(75_000 / 2204.62, abs=0.01)
    via = ValhallaRouter("http://x").build_request([LatLon(1, 2), LatLon(2, 3), LatLon(3, 4)], 2, 0)
    assert "alternates" not in via
    assert [loc["type"] for loc in via["locations"]] == ["break", "through", "break"]


def test_valhalla_parse_spreads_maneuver_time_by_distance():
    pts = [LatLon(40, -100), LatLon(40, -99.9), LatLon(40, -99.7), LatLon(40, -99.6)]
    trip = {
        "legs": [
            {
                "shape": encode_polyline(pts),
                "maneuvers": [
                    {"begin_shape_index": 0, "end_shape_index": 2, "time": 300, "length": 10,
                     "street_names": ["I 80"]},
                    {"begin_shape_index": 2, "end_shape_index": 3, "time": 100, "length": 5,
                     "street_names": ["Main St"]},
                    {"begin_shape_index": 3, "end_shape_index": 3, "time": 0, "length": 0},
                ],
            }
        ]
    }  # fmt: skip
    route = ValhallaRouter.parse_trip(trip)
    # first maneuver: 1/3 of its length at point 1 -> 1/3 of 300 s
    assert route.cum_seconds == pytest.approx([0, 100, 300, 400], abs=0.5)
    assert route.road_names[0] == "I 80"
    assert route.provider == "valhalla"


def test_valhalla_parse_joins_legs_without_duplicate_point():
    a = [LatLon(40, -100), LatLon(40, -99.9)]
    b = [LatLon(40, -99.9), LatLon(40, -99.8)]
    man = lambda: [{"begin_shape_index": 0, "end_shape_index": 1, "time": 60, "length": 5}]  # noqa: E731
    trip = {"legs": [{"shape": encode_polyline(a), "maneuvers": man()},
                     {"shape": encode_polyline(b), "maneuvers": man()}]}  # fmt: skip
    route = ValhallaRouter.parse_trip(trip)
    assert len(route.points) == 3
    assert route.cum_seconds == pytest.approx([0, 60, 120])


@responses.activate
def test_valhalla_error_becomes_provider_error():
    responses.post("http://v/route", json={"error": "No path could be found"}, status=400)
    with pytest.raises(ProviderError, match="No path"):
        ValhallaRouter("http://v/route").route([LatLon(1, 1), LatLon(2, 2)])


def test_path_miles_sums_hops():
    a, b, c = LatLon(40, -100), LatLon(40, -99), LatLon(40, -98)
    assert path_miles([a, b, c]) == pytest.approx(path_miles([a, b]) * 2, rel=1e-3)


@responses.activate
def test_osrm_parse_uses_duration_annotations():
    coords = [[-100, 40], [-99.9, 40], [-99.8, 40]]
    responses.get(
        "http://o/-100.000000,40.000000;-99.800000,40.000000",
        json={
            "code": "Ok",
            "routes": [
                {
                    "duration": 30,
                    "geometry": {"coordinates": coords},
                    "legs": [{"summary": "I 70", "distance": 1000,
                              "annotation": {"duration": [10, 20]}}],
                }
            ],
        },
    )  # fmt: skip
    (route,) = OsrmRouter("http://o").route([LatLon(40, -100), LatLon(40, -99.8)], alternates=2)
    assert route.cum_seconds == [0, 10, 30]
    assert route.road_names == ["I 70"]
    assert route.provider == "osrm"


@responses.activate
def test_timeouts_and_rate_limits_have_clear_messages():
    responses.get("http://w/", status=429, body="slow down")
    with pytest.raises(ProviderError, match="rate-limiting"):
        request_json("Open-Meteo", "GET", "http://w/")


def _meteo_item(day: str, wind: float):
    times = [f"{day}T{h:02d}:00" for h in range(24)]
    return {
        "hourly": {
            "time": times,
            "wind_speed_10m": [wind + h for h in range(24)],
            "wind_gusts_10m": [wind + 10] * 24,
            "rain": [0.1] * 24,
            "showers": [0.05] * 23 + [None],
            "snowfall": [0.0] * 24,
        }
    }


def test_open_meteo_parse_adds_rain_and_showers():
    series = OpenMeteoClient.parse(_meteo_item("2026-12-05", 10))
    day = series[date(2026, 12, 5)]
    assert len(day) == 24
    assert day[3].wind_mph == 13
    assert day[0].rain_in_hr == pytest.approx(0.15)
    assert day[23].rain_in_hr == pytest.approx(0.10)  # null showers count as 0


class CountingClient:
    def __init__(self):
        self.calls = []

    def fetch(self, cells, start, end):
        self.calls.append(list(cells))
        out = {}
        for c in cells:
            days = {}
            d = start
            while d <= end:
                days.update(OpenMeteoClient.parse(_meteo_item(d.isoformat(), c[0])))
                d += timedelta(days=1)
            out[c] = days
        return out


def test_weather_service_dedupes_cells_and_uses_cache():
    client = CountingClient()
    svc = WeatherService(client, ttl=60)
    t = datetime(2026, 12, 5, 10, 20, tzinfo=UTC)
    near = [LatLon(40.01, -100.01), LatLon(40.02, -100.02)]  # same 0.1° cell
    res = svc.at_times([(near[0], t), (near[1], t + timedelta(minutes=50))])
    assert len(client.calls) == 1 and len(client.calls[0]) == 1
    # nearest hour: 10:20 -> 10:00, 11:10 -> 11:00; wind = cell lat + hour
    assert res[0][1] == datetime(2026, 12, 5, 10, tzinfo=UTC)
    assert res[1][0].wind_mph == pytest.approx(40.0 + 11)
    svc.at_times([(near[0], t)])
    assert len(client.calls) == 1  # served from cache


def test_weather_grid_spans_midnight():
    client = CountingClient()
    grid = WeatherService(client, ttl=60).hourly_grid(
        [LatLon(40, -100)], datetime(2026, 12, 5, 22, 30, tzinfo=UTC), 4
    )
    assert [g[0].wind_mph for g in grid] == [62, 63, 40, 41]


def test_snap_to_grid():
    assert snap(LatLon(40.04, -100.06)) == (40.0, -100.1)


@responses.activate
def test_geocode_formats_and_dedupes_labels(settings):
    settings.TRIPS = {**settings.TRIPS, "PHOTON_URL": "http://p/api/"}
    feature = {
        "geometry": {"coordinates": [-87.6, 41.8]},
        "properties": {"name": "Chicago", "state": "Illinois", "country": "United States"},
    }
    responses.get("http://p/api/", json={"features": [feature, feature]})
    results = geocoding.search("chicago")
    assert results == [
        {"label": "Chicago, Illinois, United States", "lat": 41.8, "lon": -87.6, "kind": ""}
    ]
