"""A made-up fleet, in the shapes that the Entopizo Pro API answers with."""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from homeassistant.const import CONF_API_KEY, CONF_URL
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.entopizo_pro.const import DOMAIN

BASE = "https://pro.entopizo.com/api/public/v1"
VAN = "00000000-0000-4000-8000-000000000001"
FRIDGE = "00000000-0000-4000-8000-000000000002"

VEHICLES = [
    {
        "id": VAN,
        "name": "Van",
        "plate": "ABC-1234",
        "vin": None,
        "brand": "Iveco",
        "model": "Daily",
        "category": "van",
        "odometerKm": 1000,
        "engineHours": None,
    },
    # Reports sensors only, so never has a location.
    {
        "id": FRIDGE,
        "name": "Fridge",
        "plate": None,
        "vin": None,
        "brand": None,
        "model": None,
        "category": "other",
        "odometerKm": None,
        "engineHours": None,
    },
]
POSITIONS = [
    {
        "vehicleId": VAN,
        "status": "moving",
        "time": "2026-12-23T16:17:48.000Z",
        "lastSeen": "2026-12-23T16:17:49.500Z",
        "lat": 38.02,
        "lon": 23.59,
        "speedKmh": 37,
        "headingDeg": 350,
        "satellites": 13,
        "ignition": True,
    },
    {
        "vehicleId": FRIDGE,
        "status": "stopped",
        "time": None,
        "lastSeen": "2026-12-23T16:17:49.500Z",
        "lat": None,
        "lon": None,
        "speedKmh": None,
        "headingDeg": None,
        "satellites": None,
        "ignition": None,
    },
]
DETAILS = {
    "movement": True,
    "externalVoltage": 14.04,
    "batteryVoltage": 4.1,
    "gsmSignal": 89,
    "odometerKm": 1002.5,
    "engineHours": None,
    "driver": {"id": "d", "name": "Driver One", "since": "2026-10-12T10:28:36.236Z"},
}


def _sensor(key: str, kind: str, unit: str | None, value: Any, text: str) -> dict:
    return {
        "id": key,
        "name": key.title(),
        "kind": kind,
        "section": "x",
        "unit": unit,
        "value": value,
        "text": text,
        "severity": "ok",
    }


SENSORS = [
    {
        "vehicleId": FRIDGE,
        "lastSeen": None,
        "sensors": [
            _sensor("cold", "reading", "°C", -18.5, "-18,5 °C"),
            _sensor("fuel", "reading", "L", 50, "50 L"),
            _sensor("door", "state", None, 1, "Open"),
            _sensor("mode", "enum", None, 2, "Defrost"),
            _sensor("silent", "reading", "V", None, None),
        ],
    }
]
MAINTENANCE = [
    {
        "id": "m1",
        "vehicleId": VAN,
        "kind": "service",
        "title": "Oil",
        "status": "due_soon",
        "dueOn": "2027-01-05",
        "dueKm": 1500,
        "remainingDays": 13,
    }
]


def event(key: str, kind: str, time: str) -> dict[str, Any]:
    """Return an event of the van."""
    return {
        "id": key,
        "type": kind,
        "time": time,
        "endTime": None,
        "vehicleId": VAN,
        "lat": 38.0,
        "lon": 23.5,
        "speedKmh": 0,
        "geofenceName": None,
        "details": {},
    }


class FakeApi:
    """Answers requests; tests change `lists` and `errors`."""

    def __init__(self) -> None:
        """Set up the fleet."""
        self.lists: dict[str, list[dict[str, Any]]] = deepcopy(
            {
                "/vehicles": VEHICLES,
                "/positions": POSITIONS,
                "/sensors": SENSORS,
                "/maintenance": MAINTENANCE,
                "/events": [event("old", "towing", "2026-12-23T16:00:00.000Z")],
            }
        )
        self.details = deepcopy(DETAILS)
        # path -> (status, code)
        self.errors: dict[str, tuple[int, str]] = {}
        self.remaining = 50
        self.page_size: int | None = None
        self.calls: list[str] = []

    async def __call__(self, method, url, data) -> AiohttpClientMockResponse:
        """Answer one request."""
        path = url.path.removeprefix("/api/public/v1")
        self.calls.append(path)
        headers = {"X-RateLimit-Remaining": str(self.remaining)}
        if path in self.errors:
            status, code = self.errors[path]
            return AiohttpClientMockResponse(
                method,
                url,
                status=status,
                json={"status": status, "code": code, "title": code},
                headers={**headers, "Retry-After": "42"},
            )
        if path in self.lists:
            items, cursor = self.lists[path], None
            if self.page_size:
                start = int(url.query.get("cursor", 0))
                end = start + self.page_size
                cursor = str(end) if end < len(items) else None
                items = items[start:end]
            body: Any = {"data": items, "nextCursor": cursor}
        else:
            vehicle_id = path.split("/")[2]
            position = next(
                item
                for item in self.lists["/positions"]
                if item["vehicleId"] == vehicle_id
            )
            body = position | (self.details if vehicle_id == VAN else {})
        return AiohttpClientMockResponse(
            method, url, json=deepcopy(body), headers=headers
        )


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration."""


@pytest.fixture
def api(aioclient_mock: AiohttpClientMocker) -> FakeApi:
    """Return the fake API."""
    fake = FakeApi()
    aioclient_mock.get(re.compile(re.escape(BASE)), side_effect=fake)
    return fake


@pytest.fixture
def entry(hass) -> MockConfigEntry:
    """Return a config entry that is not set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Entopizo Pro",
        data={CONF_URL: "https://pro.entopizo.com", CONF_API_KEY: "ezp_live_x"},
    )
    entry.add_to_hass(hass)
    return entry
