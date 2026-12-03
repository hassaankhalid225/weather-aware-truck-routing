"""Place search via Photon (OpenStreetMap data)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.cache import cache

from trips.providers.http import request_json

PLACE_TTL_S = 24 * 3600


def _label(props: dict[str, Any]) -> str:
    parts = [props.get("name"), props.get("city"), props.get("state"), props.get("country")]
    seen: list[str] = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def search(query: str, limit: int = 6) -> list[dict[str, Any]]:
    query = " ".join(query.split())
    key = f"geo:v1:{limit}:{query.lower()}"
    if (hit := cache.get(key)) is not None:
        return hit
    payload = request_json(
        "Photon",
        "GET",
        settings.TRIPS["PHOTON_URL"],
        params={"q": query, "limit": limit, "lang": "en"},
        timeout=10,
    )
    results = []
    for feature in payload.get("features", []):
        lon, lat = feature["geometry"]["coordinates"][:2]
        props = feature.get("properties", {})
        label = _label(props)
        if label and all(r["label"] != label for r in results):
            results.append(
                {"label": label, "lat": lat, "lon": lon, "kind": props.get("osm_value", "")}
            )
    cache.set(key, results, PLACE_TTL_S)
    return results
