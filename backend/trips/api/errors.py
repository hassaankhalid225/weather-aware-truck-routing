"""One JSON error shape for the whole API: {"error": str, "fields"?: {...}}."""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler

from trips.providers.http import ProviderError

log = logging.getLogger(__name__)


def _first_message(detail) -> str:
    if isinstance(detail, dict):
        for value in detail.values():
            return _first_message(value)
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    return str(detail)


def exception_handler(exc, context):
    if isinstance(exc, ProviderError):
        log.warning("provider error: %s", exc)
        return Response(
            {"error": f"{exc.provider} {exc.message}".strip(), "provider": exc.provider},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    response = drf_handler(exc, context)
    if response is None:
        return None
    detail = response.data
    body = {"error": _first_message(detail)}
    if isinstance(detail, dict) and "detail" not in detail:
        body["fields"] = detail
    response.data = body
    return response
