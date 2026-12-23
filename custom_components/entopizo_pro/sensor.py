"""Readings of the vehicles."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    DEGREE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import MAINTENANCE_STATUSES, VEHICLE_STATUSES
from .coordinator import EntopizoConfigEntry, EntopizoCoordinator
from .entity import (
    EntopizoEntity,
    EntopizoNamedSensorEntity,
    add_entities_when_found,
    named_sensors,
)

type Value = str | float | datetime | None


@dataclass(frozen=True, kw_only=True)
class EntopizoSensorDescription(SensorEntityDescription):
    """Describes how to read a sensor."""

    value_fn: Callable[[EntopizoEntity], Value]


def _last_seen(entity: EntopizoEntity) -> datetime | None:
    last_seen = entity.position.get("lastSeen")
    return dt_util.parse_datetime(last_seen) if last_seen else None


def _meter(key: str) -> Callable[[EntopizoEntity], Value]:
    """Read a meter from the details, or from the vehicle without those."""

    def value(entity: EntopizoEntity) -> Value:
        if (reading := entity.details.get(key)) is not None:
            return reading
        return entity.vehicle.get(key)

    return value


DESCRIPTIONS = (
    EntopizoSensorDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=VEHICLE_STATUSES,
        value_fn=lambda entity: entity.position.get("status"),
    ),
    EntopizoSensorDescription(
        key="speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda entity: entity.position.get("speedKmh"),
    ),
    EntopizoSensorDescription(
        key="odometer",
        translation_key="odometer",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=_meter("odometerKm"),
    ),
    EntopizoSensorDescription(
        key="engine_hours",
        translation_key="engine_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=_meter("engineHours"),
    ),
    EntopizoSensorDescription(
        key="driver",
        translation_key="driver",
        value_fn=lambda entity: (entity.details.get("driver") or {}).get("name"),
    ),
    EntopizoSensorDescription(
        key="external_voltage",
        translation_key="external_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda entity: entity.details.get("externalVoltage"),
    ),
    EntopizoSensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda entity: entity.details.get("batteryVoltage"),
    ),
    EntopizoSensorDescription(
        key="last_seen",
        translation_key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_last_seen,
    ),
    EntopizoSensorDescription(
        key="heading",
        translation_key="heading",
        entity_registry_enabled_default=False,
        native_unit_of_measurement=DEGREE,
        value_fn=lambda entity: entity.position.get("headingDeg"),
    ),
    EntopizoSensorDescription(
        key="satellites",
        translation_key="satellites",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda entity: entity.position.get("satellites"),
    ),
    # The API does not say which unit this has.
    EntopizoSensorDescription(
        key="gsm_signal",
        translation_key="gsm_signal",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda entity: entity.details.get("gsmSignal"),
    ),
)

# Only units that leave no doubt about what is measured.
DEVICE_CLASSES = {
    "°C": SensorDeviceClass.TEMPERATURE,
    "°F": SensorDeviceClass.TEMPERATURE,
    "V": SensorDeviceClass.VOLTAGE,
    "mV": SensorDeviceClass.VOLTAGE,
    "km/h": SensorDeviceClass.SPEED,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EntopizoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""

    def find(coordinator: EntopizoCoordinator) -> Iterable[EntopizoEntity]:
        vehicles = coordinator.data.vehicles
        for vehicle_id in vehicles:
            for description in DESCRIPTIONS:
                entity = EntopizoSensor(coordinator, vehicle_id, description)
                # Not every tracker reports everything.
                if description.value_fn(entity) is not None:
                    yield entity
        for vehicle_id, sensor in named_sensors(coordinator):
            if sensor["kind"] != "state":
                yield EntopizoNamedSensor(coordinator, vehicle_id, sensor)
        for item in coordinator.data.maintenance.values():
            if item["vehicleId"] in vehicles:
                yield EntopizoMaintenanceSensor(coordinator, item)

    add_entities_when_found(entry, async_add_entities, find)


class EntopizoSensor(EntopizoEntity, SensorEntity):
    """A reading that Entopizo Pro has for any vehicle."""

    entity_description: EntopizoSensorDescription

    def __init__(
        self,
        coordinator: EntopizoCoordinator,
        vehicle_id: str,
        description: EntopizoSensorDescription,
    ) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, vehicle_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Value:
        """The reading."""
        return self.entity_description.value_fn(self)

    @property
    def options(self) -> list[str] | None:
        """The possible states; the API may use ones it does not document."""
        options = self.entity_description.options
        value = self.native_value
        if options is not None and isinstance(value, str) and value not in options:
            return [*options, value]
        return options


class EntopizoNamedSensor(EntopizoNamedSensorEntity, SensorEntity):
    """A named sensor with a number or a text, such as a fuel level."""

    def __init__(
        self,
        coordinator: EntopizoCoordinator,
        vehicle_id: str,
        sensor: dict[str, Any],
    ) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, vehicle_id, sensor)
        self._is_reading = sensor["kind"] == "reading"
        if self._is_reading:
            unit = sensor["unit"]
            self._attr_native_unit_of_measurement = unit
            self._attr_device_class = DEVICE_CLASSES.get(unit)
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> Value:
        """The reading, or None while not reported."""
        value = self.sensor.get("value")
        if value is None:
            return None
        if self._is_reading:
            try:
                return float(value)
            except ValueError:
                return None
        return str(self.sensor.get("text") or value)[:255]


class EntopizoMaintenanceSensor(EntopizoEntity, SensorEntity):
    """Whether a service or renewal of a vehicle is due."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MAINTENANCE_STATUSES
    _attr_translation_key = "maintenance"

    def __init__(self, coordinator: EntopizoCoordinator, item: dict[str, Any]) -> None:
        """Set up the sensor."""
        self.item_id: str = item["id"]
        super().__init__(coordinator, item["vehicleId"], f"maintenance_{self.item_id}")
        self._attr_translation_placeholders = {"title": item["title"]}

    @property
    def item(self) -> dict[str, Any]:
        """The schedule on this vehicle."""
        return self.coordinator.data.maintenance.get(self.item_id, {})

    @property
    def available(self) -> bool:
        """Whether the schedule still exists and could be read."""
        return (
            super().available
            and "maintenance" not in self.coordinator.failed_sections
            and bool(self.item)
        )

    @property
    def native_value(self) -> str | None:
        """The status, or None for one that is not documented."""
        status = self.item.get("status")
        return status if status in MAINTENANCE_STATUSES else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """When it is due."""
        return {
            "kind": self.item.get("kind"),
            "due_on": self.item.get("dueOn"),
            "due_km": self.item.get("dueKm"),
            "due_hours": self.item.get("dueHours"),
            "remaining_days": self.item.get("remainingDays"),
            "remaining_km": self.item.get("remainingKm"),
            "remaining_hours": self.item.get("remainingHours"),
            "last_done_on": self.item.get("lastDoneOn"),
        }
