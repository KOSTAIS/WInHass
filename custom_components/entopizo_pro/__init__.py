"""The Entopizo Pro integration."""

from __future__ import annotations

from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import EntopizoClient
from .const import DOMAIN
from .coordinator import EntopizoConfigEntry, EntopizoCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: EntopizoConfigEntry) -> bool:
    """Set up Entopizo Pro from a config entry."""
    client = EntopizoClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
    )
    coordinator = EntopizoCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EntopizoConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: EntopizoConfigEntry, device: DeviceEntry
) -> bool:
    """Allow deleting vehicles that are no longer in Entopizo Pro."""
    vehicles = entry.runtime_data.data.vehicles
    return not any(
        domain == DOMAIN and vehicle_id in vehicles
        for domain, vehicle_id in device.identifiers
    )
