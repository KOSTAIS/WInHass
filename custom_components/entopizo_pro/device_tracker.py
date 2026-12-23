"""Where the vehicles are."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EntopizoConfigEntry, EntopizoCoordinator
from .entity import EntopizoEntity, add_entities_when_found

ICONS = {
    "boat": "mdi:ferry",
    "bus": "mdi:bus",
    "motorcycle": "mdi:motorbike",
    "truck": "mdi:truck",
    "van": "mdi:van-utility",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EntopizoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the trackers."""

    def find(coordinator: EntopizoCoordinator) -> Iterable[EntopizoEntity]:
        # Units that report sensors only never have a location.
        for vehicle_id, position in coordinator.data.positions.items():
            if vehicle_id in coordinator.data.vehicles and position["lat"] is not None:
                yield EntopizoTracker(coordinator, vehicle_id)

    add_entities_when_found(entry, async_add_entities, find)


class EntopizoTracker(EntopizoEntity, TrackerEntity):
    """The location of a vehicle."""

    _attr_name = None
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator: EntopizoCoordinator, vehicle_id: str) -> None:
        """Set up the tracker."""
        super().__init__(coordinator, vehicle_id, "tracker")
        self._attr_icon = ICONS.get(self.vehicle.get("category", ""), "mdi:car")

    @property
    def latitude(self) -> float | None:
        """Latitude of the last known position."""
        return self.position.get("lat")

    @property
    def longitude(self) -> float | None:
        """Longitude of the last known position."""
        return self.position.get("lon")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes that maps and automations may use."""
        return {
            "plate": self.vehicle.get("plate"),
            "speed": self.position.get("speedKmh"),
            "course": self.position.get("headingDeg"),
        }
