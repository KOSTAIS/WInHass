"""Diagnostics without anything that identifies people or places."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import EntopizoConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EntopizoConfigEntry
) -> dict[str, Any]:
    """Return counts and kinds rather than the data itself."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "failed_sections": sorted(coordinator.failed_sections),
        "requests_remaining": coordinator.client.remaining,
        "vehicles": len(data.vehicles),
        "details": len(data.details),
        "maintenance": len(data.maintenance),
        "statuses": dict(Counter(item["status"] for item in data.positions.values())),
        "sensors": dict(
            Counter(
                f"{sensor['kind']}/{sensor['section']}/{sensor['unit']}"
                for sensors in data.sensors.values()
                for sensor in sensors.values()
            )
        ),
    }
