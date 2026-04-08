from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.logging_utils import log_with_fields


ROUTES_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"


@dataclass(frozen=True)
class RouteResult:
    distance_km: float | None
    duration_minutes: float | None
    status: str
    raw_response: dict[str, Any]


class RateLimiter:
    def __init__(self, requests_per_second: float) -> None:
        self._interval = 1.0 / requests_per_second if requests_per_second > 0 else 0
        self._next_allowed = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        if now < self._next_allowed:
            time.sleep(self._next_allowed - now)
        self._next_allowed = max(now, self._next_allowed) + self._interval


class RoutesApiError(Exception):
    pass


class RoutesClient:
    def __init__(self, api_key: str, timeout_seconds: int, rate_limiter: RateLimiter, logger: logging.Logger) -> None:
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._rate_limiter = rate_limiter
        self._logger = logger
        self._session = requests.Session()

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type((requests.RequestException, RoutesApiError)),
    )
    def compute_route(self, origin_lat: float, origin_lng: float, destination_address: str) -> RouteResult:
        self._rate_limiter.wait()
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": (
                "originIndex,destinationIndex,status,condition,distanceMeters,duration,"
                "destination.status,destination.location.latLng"
            ),
        }
        payload = {
            "origins": [
                {
                    "waypoint": {
                        "location": {
                            "latLng": {"latitude": origin_lat, "longitude": origin_lng}
                        }
                    }
                }
            ],
            "destinations": [{"waypoint": {"address": destination_address}}],
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "languageCode": "pt-BR",
            "units": "METRIC",
        }

        response = self._session.post(
            ROUTES_URL,
            json=payload,
            headers=headers,
            timeout=self._timeout_seconds,
        )
        if response.status_code == 429:
            raise RoutesApiError("Rate limit returned by Routes API")
        response.raise_for_status()

        lines = [line for line in response.text.splitlines() if line.strip()]
        if not lines:
            raise RoutesApiError("Empty response from Routes API")

        result = response.json() if len(lines) == 1 else json.loads(lines[0])
        status = result.get("status", {}).get("code") or result.get("condition") or "OK"

        if result.get("status", {}).get("code") and result["status"]["code"] != 0:
            log_with_fields(
                self._logger,
                logging.WARNING,
                "Routes API returned non-zero status",
                status=result["status"],
                destination_address=destination_address,
            )
            return RouteResult(None, None, f"API_STATUS_{result['status']['code']}", result)

        distance_meters = result.get("distanceMeters")
        duration_text = result.get("duration")
        duration_minutes = _duration_to_minutes(duration_text) if duration_text else None

        return RouteResult(
            distance_km=round(distance_meters / 1000.0, 3) if distance_meters is not None else None,
            duration_minutes=round(duration_minutes, 2) if duration_minutes is not None else None,
            status=status,
            raw_response=result,
        )


def _duration_to_minutes(value: str) -> float:
    seconds = float(value.rstrip("s"))
    return seconds / 60.0
