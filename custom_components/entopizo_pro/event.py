"""Events of the vehicles: geofences, overspeed, alarms, towing and more."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_TYPES
from .coordinator import EntopizoConfigEntry, EntopizoCoordinator
from .entity import EntopizoEntity, add_entities_when_found


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EntopizoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the event entities."""

    def find(coordinator: EntopizoCoordinator) -> Iterable[EntopizoEntity]:
        if "events" not in coordinator.failed_sections:
            for vehicle_id in coordinator.data.vehicles:
                yield EntopizoEvent(coordinator, vehicle_id)

    add_entities_when_found(entry, async_add_entities, find)


class EntopizoEvent(EntopizoEntity, EventEntity):
    """The latest event of a vehicle."""

    _attr_translation_key = "vehicle_event"

    def __init__(self, coordinator: EntopizoCoordinator, vehicle_id: str) -> None:
        """Set up the event entity."""
        super().__init__(coordinator, vehicle_id, "event")
        self._attr_event_types = list(EVENT_TYPES)

    @property
    def available(self) -> bool:
        """Whether events could be read."""
        return super().available and "events" not in self.coordinator.failed_sections

    @callback
    def _handle_coordinator_update(self) -> None:
        """Pass on each new event of this vehicle, oldest first."""
        triggered = False
        for event in self.coordinator.new_events:
            if event["vehicleId"] != self.vehicle_id:
                continue
            if event["type"] not in self.event_types:
                # The API may gain types that this integration does not know.
                self._attr_event_types = [*self.event_types, event["type"]]
            self._trigger_event(event["type"], _attributes(event))
            self.async_write_ha_state()
            triggered = True
        if not triggered:
            super()._handle_coordinator_update()


def _attributes(event: dict[str, Any]) -> dict[str, Any]:
    # Not called latitude/longitude: that would put the event on the map.
    return {
        "time": event["time"],
        "end_time": event.get("endTime"),
        "event_latitude": event.get("lat"),
        "event_longitude": event.get("lon"),
        "speed": event.get("speedKmh"),
        "geofence": event.get("geofenceName"),
        "details": event.get("details") or {},
    }
