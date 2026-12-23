"""Tests of the config, reauth and options flows."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_SCAN_INTERVAL, CONF_URL
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.entopizo_pro.const import DOMAIN

INPUT = {CONF_API_KEY: " ezp_live_new ", CONF_URL: "https://pro.entopizo.com/#/login"}


async def start(hass, data):
    """Submit the first form."""
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(flow["flow_id"], data)


async def test_user(hass, api):
    """A working key creates an entry with a tidy address."""
    result = await start(hass, INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_API_KEY: "ezp_live_new",
        CONF_URL: "https://pro.entopizo.com",
    }
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (401, "invalid_key", "invalid_auth"),
        (403, "scope_missing", "missing_scope"),
        (403, "ip_not_allowed", "cannot_connect"),
        (429, "rate_limited", "rate_limited"),
        (500, "internal_error", "cannot_connect"),
    ],
)
async def test_errors(hass, api, status, code, error):
    """Errors are shown, after which it can be tried again."""
    api.errors["/positions"] = (status, code)
    result = await start(hass, INPUT)
    assert result["errors"] == {"base": error}
    api.errors.clear()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


@pytest.mark.parametrize("url", ["http://pro.entopizo.com", "pro.entopizo.com", "x"])
async def test_only_https(hass, api, url):
    """The key is never sent in the clear."""
    result = await start(hass, INPUT | {CONF_URL: url})
    assert result["errors"] == {CONF_URL: "invalid_url"}
    assert not api.calls


async def test_already_configured(hass, api, entry):
    """The same key cannot be added twice."""
    result = await start(hass, INPUT | {CONF_API_KEY: "ezp_live_x"})
    assert result["reason"] == "already_configured"


async def test_reauth(hass, api, entry):
    """A new key replaces the old one."""
    flow = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_KEY: "ezp_live_new"}
    )
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "ezp_live_new"
    await hass.async_block_till_done()


async def test_options(hass, api, entry):
    """The interval can be changed and is applied."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_SCAN_INTERVAL: 120}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 120
