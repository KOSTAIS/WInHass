"""On/off states of the vehicles."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EntopizoConfigEntry, EntopizoCoordinator
from .entity import (
    EntopizoEntity,
    EntopizoNamedSensorEntity,
    add_entities_when_found,
    named_sensors,
)


@dataclass(frozen=True, kw_only=True)
class EntopizoBinarySensorDescription(BinarySensorEntityDescription):
    """Describes how to read a binary sensor."""

    value_fn: Callable[[dict[str, Any]], bool | None]


def _moving(position: dict[str, Any]) -> bool | None:
    if not (status := position.get("status")):
        return None
    # Vehicles that drive are sometimes "running" instead of "moving".
    return status == "moving" or (
        status == "running" and (position.get("speedKmh") or 0) > 0
    )


DESCRIPTIONS = (
    EntopizoBinarySensorDescription(
        key="ignition",
        translation_key="ignition",
        value_fn=lambda position: position.get("ignition"),
    ),
    EntopizoBinarySensorDescription(
        key="moving",
        device_class=BinarySensorDeviceClass.MOVING,
        value_fn=_moving,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EntopizoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""

    def find(coordinator: EntopizoCoordinator) -> Iterable[EntopizoEntity]:
        for vehicle_id, position in coordinator.data.positions.items():
            if vehicle_id not in coordinator.data.vehicles:
                continue
            for description in DESCRIPTIONS:
                if description.value_fn(position) is not None:
                    yield EntopizoBinarySensor(coordinator, vehicle_id, description)
        for vehicle_id, sensor in named_sensors(coordinator):
            if sensor["kind"] == "state":
                yield EntopizoNamedBinarySensor(coordinator, vehicle_id, sensor)

    add_entities_when_found(entry, async_add_entities, find)


class EntopizoBinarySensor(EntopizoEntity, BinarySensorEntity):
    """An on/off state that every vehicle has."""

    entity_description: EntopizoBinarySensorDescription

    def __init__(
        self,
        coordinator: EntopizoCoordinator,
        vehicle_id: str,
        description: EntopizoBinarySensorDescription,
    ) -> None:
        """Set up the binary sensor."""
        super().__init__(coordinator, vehicle_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """The state, or None while unknown."""
        return self.entity_description.value_fn(self.position)


class EntopizoNamedBinarySensor(EntopizoNamedSensorEntity, BinarySensorEntity):
    """A named sensor that is on (1) or off (0), such as a door."""

    @property
    def is_on(self) -> bool | None:
        """The state, or None while not reported."""
        value = self.sensor.get("value")
        try:
            return None if value is None else float(value) != 0
        except ValueError:
            return None
