"""Shared HTTP session: timeouts, retries with backoff, and one error type."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)


class ProviderError(Exception):
    """A third-party API failed or returned something we can't use."""

    def __init__(self, provider: str, message: str, *, status: int | None = None):
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.message = message
        self.status = status


@lru_cache(maxsize=1)
def session() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=2,
        connect=2,
        read=1,
        backoff_factor=0.8,
        status_forcelist=(429, 502, 503, 504),
        allowed_methods=frozenset({"GET", "POST"}),
        # Free APIs can send Retry-After: 60 on rate limits. Waiting that long inside a
        # web request is worse than failing fast with a clear message.
        respect_retry_after_header=False,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=16)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    s.headers["User-Agent"] = settings.TRIPS["USER_AGENT"]
    return s


def request_json(
    provider: str,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    json: dict[str, Any] | None = None,
    timeout: float | None = None,
) -> Any:
    timeout = timeout or settings.TRIPS["HTTP_TIMEOUT_S"]
    try:
        resp = session().request(method, url, params=params, json=json, timeout=timeout)
    except requests.Timeout as exc:
        raise ProviderError(provider, "timed out, please try again") from exc
    except requests.RequestException as exc:
        log.warning("%s request failed: %s", provider, exc)
        raise ProviderError(provider, "could not be reached") from exc

    if resp.status_code == 429:
        raise ProviderError(
            provider, "is rate-limiting requests; please wait a minute and try again", status=429
        )
    try:
        payload = resp.json()
    except ValueError as exc:
        raise ProviderError(
            provider,
            f"returned an unreadable response ({resp.status_code})",
            status=resp.status_code,
        ) from exc

    if resp.status_code >= 400:
        detail = ""
        if isinstance(payload, dict):
            detail = str(
                payload.get("error") or payload.get("reason") or payload.get("message") or ""
            )
        raise ProviderError(provider, detail or f"HTTP {resp.status_code}", status=resp.status_code)
    return payload
