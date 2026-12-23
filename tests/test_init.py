"""Tests of polling and the entities."""

from datetime import timedelta

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.entopizo_pro import async_remove_config_entry_device
from custom_components.entopizo_pro.const import DOMAIN
from custom_components.entopizo_pro.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import FRIDGE, VAN, event


@pytest.fixture
async def loaded(hass, entry, api, freezer):
    """Set up the integration."""
    freezer.move_to("2026-12-23T16:18:00Z")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def poll(hass, freezer, seconds=31):
    """Let time pass until after the next poll."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_entities(hass, loaded):
    """Every kind of data ends up in the right entity."""
    tracker = hass.states.get("device_tracker.van")
    assert tracker.attributes["latitude"] == 38.02
    assert tracker.attributes["plate"] == "ABC-1234"
    assert hass.states.get("device_tracker.fridge") is None

    for entity_id, state in {
        "sensor.van_status": "moving",
        "sensor.van_speed": "37",
        "sensor.van_odometer": "1002.5",
        "sensor.van_driver": "Driver One",
        "sensor.van_vehicle_battery_voltage": "14.04",
        "sensor.van_last_seen": "2026-12-23T16:17:49+00:00",
        "sensor.van_maintenance_oil": "due_soon",
        "binary_sensor.van_ignition": "on",
        "binary_sensor.van_moving": "on",
        "event.van_event": "unknown",
        "sensor.fridge_cold": "-18.5",
        "sensor.fridge_mode": "Defrost",
        "sensor.fridge_silent": "unknown",
        "binary_sensor.fridge_door": "on",
    }.items():
        assert hass.states.get(entity_id).state == state, entity_id

    cold = hass.states.get("sensor.fridge_cold").attributes
    assert cold["device_class"] == "temperature"
    assert cold["unit_of_measurement"] == "°C"
    assert "device_class" not in hass.states.get("sensor.fridge_fuel").attributes
    # Nothing that the tracker does not report.
    assert hass.states.get("sensor.van_engine_hours") is None
    assert hass.states.get("sensor.fridge_speed") is None


async def test_events_fire_once(hass, loaded, api, freezer):
    """New events fire once, oldest first; old and repeated ones do not."""
    seen = []

    @callback
    def listener(changed):
        state = changed.data["new_state"]
        if state.entity_id == "event.van_event" and "event_type" in state.attributes:
            seen.append(state.attributes["event_type"])

    hass.bus.async_listen("state_changed", listener)
    api.lists["/events"] = [
        event("b", "brand_new_type", "2026-12-23T16:18:20.000Z"),
        event("a", "ignition_on", "2026-12-23T16:18:10.000Z"),
        *api.lists["/events"],
    ]
    await poll(hass, freezer, 61)
    assert seen == ["ignition_on", "brand_new_type"]
    fired = hass.states.get("event.van_event").state
    await poll(hass, freezer, 61)
    api.errors["/positions"] = (500, "internal_error")
    await poll(hass, freezer, 61)
    del api.errors["/positions"]
    await poll(hass, freezer, 61)
    assert seen.count("ignition_on") == 1
    state = hass.states.get("event.van_event")
    assert state.state == fired
    assert state.attributes["event_type"] == "brand_new_type"
    assert state.attributes["event_latitude"] == 38.0


async def test_undocumented_status(hass, loaded, api, freezer):
    """A status that the API does not document is shown, not an error."""
    api.lists["/positions"][0]["status"] = "hovering"
    await poll(hass, freezer)
    assert hass.states.get("sensor.van_status").state == "hovering"


async def test_running_and_driving_is_moving(hass, loaded, api, freezer):
    """The API also says "running" for vehicles that drive."""
    api.lists["/positions"][0]["status"] = "running"
    await poll(hass, freezer)
    assert hass.states.get("binary_sensor.van_moving").state == "on"
    api.lists["/positions"][0]["speedKmh"] = 0
    await poll(hass, freezer)
    assert hass.states.get("binary_sensor.van_moving").state == "off"


async def test_missing_scopes(hass, entry, api, freezer):
    """A key without optional scopes works, and is not asked in vain."""
    for path in ("/sensors", "/events", "/maintenance"):
        api.errors[path] = (403, "scope_missing")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.van_speed").state == "37"
    assert hass.states.get("event.van_event") is None
    await poll(hass, freezer, 61)
    assert api.calls.count("/sensors") == 1


async def test_section_failure_recovers(hass, loaded, api, freezer):
    """A failing list only affects its own entities."""
    api.errors["/sensors"] = (500, "internal_error")
    await poll(hass, freezer, 61)
    assert hass.states.get("sensor.fridge_cold").state == "unavailable"
    assert hass.states.get("sensor.van_speed").state == "37"
    del api.errors["/sensors"]
    await poll(hass, freezer, 61)
    assert hass.states.get("sensor.fridge_cold").state == "-18.5"


async def test_rate_limit(hass, loaded, api, freezer):
    """Too many requests: wait as long as the API asks."""
    api.errors["/positions"] = (429, "rate_limited")
    await poll(hass, freezer)
    assert hass.states.get("sensor.van_speed").state == "unavailable"
    calls = len(api.calls)
    await poll(hass, freezer, 35)
    assert len(api.calls) == calls
    del api.errors["/positions"]
    await poll(hass, freezer, 10)
    assert hass.states.get("sensor.van_speed").state == "37"


async def test_few_requests_left(hass, entry, api):
    """Details are skipped when the key is nearly out of requests."""
    api.remaining = 5
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert not [path for path in api.calls if path.endswith("/position")]


async def test_daily_requests(hass, loaded, api, freezer):
    """An hour at the fastest setting stays within the daily limit."""
    api.calls.clear()
    for _ in range(120):
        await poll(hass, freezer, 30)
    assert 0 < len(api.calls) * 24 < 10_000


async def test_paging(hass, entry, api):
    """All pages are read."""
    api.page_size = 1
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert len(entry.runtime_data.data.vehicles) == 2


async def test_key_revoked(hass, loaded, api, freezer):
    """A revoked key asks for a new one."""
    api.errors["/positions"] = (401, "invalid_key")
    await poll(hass, freezer)
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_not_reachable(hass, entry, api):
    """Setup is retried."""
    api.errors["/positions"] = (500, "internal_error")
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_vehicle_added_and_removed(hass, loaded, api, freezer):
    """Vehicles come and go without a restart."""
    await async_setup_component(hass, "homeassistant", {})
    new = "00000000-0000-4000-8000-000000000003"
    api.lists["/vehicles"][1] |= {"id": new, "name": "New"}
    api.lists["/positions"][1] |= {"vehicleId": new, "lat": 1.0, "lon": 1.0}
    api.lists["/sensors"] = []
    await poll(hass, freezer, 901)
    assert hass.states.get("device_tracker.new") is not None
    assert hass.states.get("sensor.fridge_status").state == "unavailable"

    registry = dr.async_get(hass)
    gone = registry.async_get_device({(DOMAIN, FRIDGE)})
    van = registry.async_get_device({(DOMAIN, VAN)})
    assert await async_remove_config_entry_device(hass, loaded, gone)
    assert not await async_remove_config_entry_device(hass, loaded, van)


async def test_unload_and_diagnostics(hass, loaded):
    """Diagnostics reveal no key, name, plate or place."""
    text = str(await async_get_config_entry_diagnostics(hass, loaded))
    for secret in ("ezp_live_x", "Van", "ABC-1234", "38.02", "Driver One", VAN):
        assert secret not in text
    assert await hass.config_entries.async_unload(loaded.entry_id)
