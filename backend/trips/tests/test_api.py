from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from trips.api import views
from trips.domain import LatLon
from trips.providers.http import ProviderError
from trips.services.planner import TripPlanner
from trips.tests.factories import FakeRouter, FakeWeather, straight_route

ORIGIN = LatLon(40.0, -100.0)
DEST = straight_route(ORIGIN).points[-1]


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def fake_planner(monkeypatch):
    def make():
        detour = lambda wps: [straight_route(ORIGIN, mph=48, lat_shift=wps[1].lat - ORIGIN.lat)]  # noqa: E731
        return TripPlanner(FakeRouter(direct=[straight_route(ORIGIN)], detour=detour),
                           FakeRouter("osrm"), FakeWeather())  # fmt: skip

    monkeypatch.setattr(views, "TripPlanner", make)
    monkeypatch.setattr(views, "WeatherService", FakeWeather)


def body(**overrides):
    data = {
        "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon, "label": "Origin"},
        "destination": {"lat": DEST.lat, "lon": DEST.lon, "label": "Dest"},
        "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
        "load_lb": 30_000,
        "interval_miles": 25,
    }
    data.update(overrides)
    return data


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_plan_routes_success(client, fake_planner):
    resp = client.post("/api/routes", body(), format="json")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert len(data["routes"]) == 3
    assert data["recommendation"]["route_id"] in {"A", "B", "C"}
    assert sum(r["recommended"] for r in data["routes"]) == 1


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"load_lb": 0}, "more than 0"),
        ({"load_lb": 90_000}, "80,000"),
        ({"interval_miles": 30}, "valid choice"),
        ({"departure": (timezone.now() - timedelta(hours=3)).isoformat()}, "past"),
        ({"departure": (timezone.now() + timedelta(hours=80)).isoformat()}, "72 hours"),
        ({"destination": {"lat": ORIGIN.lat + 0.001, "lon": ORIGIN.lon}}, "same place"),
        ({"origin": {"query": "Chicago"}, "destination": {"query": " chicago "}}, "same place"),
        ({"origin": {}}, "Enter a place"),
    ],
)
def test_plan_routes_validation(client, overrides, message):
    resp = client.post("/api/routes", body(**overrides), format="json")
    assert resp.status_code == 400
    assert message in resp.json()["error"]


def test_free_text_places_are_geocoded(client, fake_planner, monkeypatch):
    places = {"a": (ORIGIN.lat, ORIGIN.lon), "b": (DEST.lat, DEST.lon)}
    monkeypatch.setattr(
        views.geocoding, "search",
        lambda q, limit=6: [{"label": q, "lat": places[q][0], "lon": places[q][1]}],
    )  # fmt: skip
    resp = client.post(
        "/api/routes", body(origin={"query": "a"}, destination={"query": "b"}), format="json"
    )
    assert resp.status_code == 200


def test_unknown_place_is_a_clear_400(client, monkeypatch):
    monkeypatch.setattr(views.geocoding, "search", lambda q, limit=6: [])
    resp = client.post("/api/routes", body(origin={"query": "Nowhereville"}), format="json")
    assert resp.status_code == 400
    assert "Nowhereville" in resp.json()["error"]


def test_provider_failure_is_502(client, monkeypatch):
    class Broken:
        def plan(self, req):
            raise ProviderError("Open-Meteo", "timed out, please try again")

    monkeypatch.setattr(views, "TripPlanner", Broken)
    resp = client.post("/api/routes", body(), format="json")
    assert resp.status_code == 502
    assert resp.json()["error"] == "Open-Meteo timed out, please try again"


def test_heatmap_endpoint(client, fake_planner):
    trace = [[p.lat, p.lon] for p in straight_route(ORIGIN).points[::10]]
    payload = {"traces": [trace], "departure": body()["departure"], "load_lb": 10_000}
    resp = client.post("/api/heatmap", payload, format="json")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["hours"] == 49 and len(data["frames"]["risk"]) == 49


def test_heatmap_rejects_bad_points(client):
    payload = {"traces": [[[100, 0], [1, 1]]], "departure": body()["departure"], "load_lb": 1}
    assert client.post("/api/heatmap", payload, format="json").status_code == 400


def test_geocode_short_query_returns_nothing(client):
    assert client.get("/api/geocode?q=a").json() == {"results": []}
