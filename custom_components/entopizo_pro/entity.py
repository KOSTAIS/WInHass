"""Shared parts of the Entopizo Pro entities."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.const import CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EntopizoConfigEntry, EntopizoCoordinator


@callback
def add_entities_when_found(
    entry: EntopizoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    find: Callable[[EntopizoCoordinator], Iterable[EntopizoEntity]],
) -> None:
    """Add what `find` yields now, and whatever it newly yields later."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new: list[Entity] = []
        for entity in find(coordinator):
            assert entity.unique_id
            if entity.unique_id not in known:
                known.add(entity.unique_id)
                new.append(entity)
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class EntopizoEntity(CoordinatorEntity[EntopizoCoordinator]):
    """An entity of one vehicle."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EntopizoCoordinator, vehicle_id: str, key: str
    ) -> None:
        """Set up the entity."""
        super().__init__(coordinator)
        self.vehicle_id = vehicle_id
        self._attr_unique_id = f"{vehicle_id}_{key}"
        vehicle = self.vehicle
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vehicle_id)},
            name=vehicle["name"],
            manufacturer=vehicle.get("brand"),
            model=vehicle.get("model"),
            serial_number=vehicle.get("vin"),
            configuration_url=coordinator.config_entry.data[CONF_URL],
        )

    @property
    def vehicle(self) -> dict[str, Any]:
        """The vehicle itself."""
        return self.coordinator.data.vehicles.get(self.vehicle_id, {})

    @property
    def position(self) -> dict[str, Any]:
        """The latest position."""
        return self.coordinator.data.positions.get(self.vehicle_id, {})

    @property
    def details(self) -> dict[str, Any]:
        """The more detailed, but less often refreshed, position."""
        return self.coordinator.data.details.get(self.vehicle_id, {})

    @property
    def available(self) -> bool:
        """Whether the vehicle is still in Entopizo Pro."""
        return super().available and bool(self.vehicle)


class EntopizoNamedSensorEntity(EntopizoEntity):
    """A sensor that was given a name in Entopizo Pro."""

    def __init__(
        self,
        coordinator: EntopizoCoordinator,
        vehicle_id: str,
        sensor: dict[str, Any],
    ) -> None:
        """Set up the entity."""
        self.sensor_id: str = sensor["id"]
        super().__init__(coordinator, vehicle_id, f"sensor_{self.sensor_id}")
        self._attr_name = sensor["name"]

    @property
    def sensor(self) -> dict[str, Any]:
        """The sensor as Entopizo Pro last reported it."""
        sensors = self.coordinator.data.sensors.get(self.vehicle_id, {})
        return sensors.get(self.sensor_id, {})

    @property
    def available(self) -> bool:
        """Whether the sensor could be read."""
        return (
            super().available
            and "sensors" not in self.coordinator.failed_sections
            and bool(self.sensor)
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The reading as the Entopizo Pro app shows it."""
        return {
            "text": self.sensor.get("text"),
            "severity": self.sensor.get("severity"),
        }


def named_sensors(
    coordinator: EntopizoCoordinator,
) -> Iterable[tuple[str, dict[str, Any]]]:
    """Yield vehicle id and sensor of every named sensor."""
    for vehicle_id, sensors in coordinator.data.sensors.items():
        if vehicle_id in coordinator.data.vehicles:
            for sensor in sensors.values():
                yield vehicle_id, sensor
