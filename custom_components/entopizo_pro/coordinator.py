"""Polls Entopizo Pro within the request limits of one API key."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    EntopizoAuthError,
    EntopizoClient,
    EntopizoError,
    EntopizoNotFoundError,
    EntopizoRateLimitError,
    EntopizoScopeError,
)
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DETAILS_INTERVAL,
    DOMAIN,
    EVENTS_INTERVAL,
    EVENTS_LOOKBACK,
    EVENTS_MAX_LOOKBACK,
    MAINTENANCE_INTERVAL,
    MISSING_SCOPE_INTERVAL,
    SENSORS_INTERVAL,
    VEHICLES_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# Polls never land exactly on time; do not skip a whole cycle over a second.
TOLERANCE = timedelta(seconds=5)
FIRST_DETAILS = 10
MAX_DETAILS = 20
# Leave some requests for the lists, and for other users of the same key.
KEEP_REQUESTS = 10
_NEVER = datetime.min.replace(tzinfo=UTC)

type EntopizoConfigEntry = ConfigEntry[EntopizoCoordinator]
type Items = dict[str, dict[str, Any]]


@dataclass
class EntopizoData:
    """Everything known about the fleet, by vehicle id unless noted."""

    vehicles: Items = field(default_factory=dict)
    positions: Items = field(default_factory=dict)
    details: Items = field(default_factory=dict)
    # vehicle id -> sensor id -> sensor
    sensors: dict[str, Items] = field(default_factory=dict)
    # maintenance item id -> item
    maintenance: Items = field(default_factory=dict)


class EntopizoCoordinator(DataUpdateCoordinator[EntopizoData]):
    """Positions on every poll, everything else on its own slower schedule."""

    config_entry: EntopizoConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EntopizoConfigEntry,
        client: EntopizoClient,
    ) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.client = client
        self.data = EntopizoData()
        # Events that arrived with the latest poll, oldest first.
        self.new_events: list[dict[str, Any]] = []
        self.failed_sections: set[str] = set()
        self._due: dict[str, datetime] = {}
        self._details_at: dict[str, datetime] = {}
        self._events_until: datetime | None = None
        self._seen_events: set[str] = set()

    async def _async_update_data(self) -> EntopizoData:
        # Listeners are also called after a failed poll: never repeat events.
        self.new_events = []
        now = dt_util.utcnow()
        try:
            await self._update_positions()
            await self._section("vehicles", VEHICLES_INTERVAL, now, self._vehicles)
            await self._section("sensors", SENSORS_INTERVAL, now, self._sensors)
            await self._section(
                "maintenance", MAINTENANCE_INTERVAL, now, self._maintenance
            )
            await self._update_details(now)
            # Last, so that a failure above cannot swallow events.
            await self._section("events", EVENTS_INTERVAL, now, self._events)
        except EntopizoAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EntopizoRateLimitError as err:
            raise UpdateFailed(str(err), retry_after=err.retry_after) from err
        except EntopizoError as err:
            raise UpdateFailed(str(err)) from err
        return self.data

    async def _section(
        self,
        name: str,
        interval: timedelta,
        now: datetime,
        update: Callable[[], Awaitable[timedelta | None]],
    ) -> None:
        """Update one part when due; its failure does not affect the others.

        The update may return a longer interval to use until next time.
        """
        if (due := self._due.get(name)) and now < due - TOLERANCE:
            return
        try:
            interval = await update() or interval
        except (EntopizoAuthError, EntopizoRateLimitError):
            raise
        except EntopizoError as err:
            # Nothing works without the vehicles themselves.
            if name == "vehicles" and not self.data.vehicles:
                raise
            if isinstance(err, EntopizoScopeError):
                interval = MISSING_SCOPE_INTERVAL
            if name not in self.failed_sections:
                if isinstance(err, EntopizoScopeError):
                    _LOGGER.info("The API key does not give access to %s", name)
                else:
                    _LOGGER.warning("Could not update %s: %s", name, err)
            self.failed_sections.add(name)
        else:
            if name in self.failed_sections:
                _LOGGER.info("Updating %s works again", name)
            self.failed_sections.discard(name)
        self._due[name] = now + interval

    async def _update_positions(self) -> None:
        self.data.positions = {
            item["vehicleId"]: item for item in await self.client.positions()
        }

    async def _vehicles(self) -> None:
        self.data.vehicles = {item["id"]: item for item in await self.client.vehicles()}

    async def _sensors(self) -> timedelta:
        vehicles = await self.client.sensors()
        self.data.sensors = {
            item["vehicleId"]: {sensor["id"]: sensor for sensor in item["sensors"]}
            for item in vehicles
        }
        return SENSORS_INTERVAL * max(1, math.ceil(len(vehicles) / 100))

    async def _maintenance(self) -> None:
        self.data.maintenance = {
            item["id"]: item for item in await self.client.maintenance()
        }

    async def _update_details(self, now: datetime) -> None:
        """Refresh the vehicles whose details are oldest, a few per poll."""
        known = self.data.positions.keys() & self.data.vehicles.keys()
        self.data.details = {
            vehicle_id: details
            for vehicle_id, details in self.data.details.items()
            if vehicle_id in known
        }
        assert self.update_interval
        if self._details_at:
            per_poll = round(self.update_interval.total_seconds() / 30)
            count = min(MAX_DETAILS, max(1, per_poll))
        else:
            count = FIRST_DETAILS
        self._details_at = {
            vehicle_id: at
            for vehicle_id, at in self._details_at.items()
            if vehicle_id in known
        }

        due = [
            vehicle_id
            for vehicle_id in known
            if (at := self._details_at.get(vehicle_id)) is None
            or now >= at + DETAILS_INTERVAL - TOLERANCE
        ]
        due.sort(key=lambda vehicle_id: self._details_at.get(vehicle_id, _NEVER))
        for vehicle_id in due[:count]:
            remaining = self.client.remaining
            if remaining is not None and remaining < KEEP_REQUESTS:
                return
            self._details_at[vehicle_id] = now
            try:
                details = await self.client.position_details(vehicle_id)
            except EntopizoNotFoundError:
                self.data.details.pop(vehicle_id, None)
            except (EntopizoAuthError, EntopizoRateLimitError):
                raise
            except EntopizoError as err:
                _LOGGER.debug("Could not read details of %s: %s", vehicle_id, err)
                return
            else:
                self.data.details[vehicle_id] = details

    async def _events(self) -> None:
        now = dt_util.utcnow()
        start = now - EVENTS_LOOKBACK
        if self._events_until:
            # After an outage, also fetch what happened meanwhile.
            start = max(
                now - EVENTS_MAX_LOOKBACK,
                min(start, self._events_until - EVENTS_LOOKBACK),
            )
        events = await self.client.events(start, now)
        if self._events_until:
            new = {
                event["id"]: event
                for event in events
                if event["id"] not in self._seen_events
            }
            self.new_events = sorted(new.values(), key=lambda event: event["time"])
        # The first poll only learns what already happened before the start.
        self._seen_events = {event["id"] for event in events}
        self._events_until = now
