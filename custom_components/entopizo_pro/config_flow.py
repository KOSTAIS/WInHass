"""Config flow for Entopizo Pro."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY, CONF_SCAN_INTERVAL, CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    EntopizoAuthError,
    EntopizoClient,
    EntopizoError,
    EntopizoRateLimitError,
    EntopizoScopeError,
)
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import EntopizoConfigEntry

_LOGGER = logging.getLogger(__name__)

API_KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): API_KEY_SELECTOR,
        vol.Required(CONF_URL, default=DEFAULT_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
    }
)
KEY_SCHEMA = vol.Schema({vol.Required(CONF_API_KEY): API_KEY_SELECTOR})


def _origin(address: str) -> str | None:
    """Return scheme and host of the address; the key only goes over https."""
    try:
        url = URL(address.strip())
        return str(url.origin()) if url.scheme == "https" else None
    except ValueError:
        return None


async def _check(hass: HomeAssistant, url: str, api_key: str) -> dict[str, str]:
    """Try the key on the two lists that the integration cannot do without."""
    client = EntopizoClient(async_get_clientsession(hass), url, api_key)
    try:
        await client.vehicles()
        await client.positions()
    except EntopizoAuthError:
        return {"base": "invalid_auth"}
    except EntopizoScopeError:
        return {"base": "missing_scope"}
    except EntopizoRateLimitError:
        return {"base": "rate_limited"}
    except EntopizoError as err:
        _LOGGER.debug("Could not connect: %s", err)
        return {"base": "cannot_connect"}
    return {}


class EntopizoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for an API key."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: EntopizoConfigEntry,
    ) -> EntopizoOptionsFlow:
        """Return the options flow."""
        return EntopizoOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the first step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            if url := _origin(user_input[CONF_URL]):
                self._async_abort_entries_match({CONF_API_KEY: api_key})
                errors = await _check(self.hass, url, api_key)
                if not errors:
                    return self.async_create_entry(
                        title="Entopizo Pro",
                        data={CONF_URL: url, CONF_API_KEY: api_key},
                    )
            else:
                errors[CONF_URL] = "invalid_url"
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start when the key stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            api_key = user_input[CONF_API_KEY].strip()
            errors = await _check(self.hass, entry.data[CONF_URL], api_key)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: api_key}
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=KEY_SCHEMA, errors=errors
        )


class EntopizoOptionsFlow(OptionsFlowWithReload):
    """Asks how often to poll."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the only step."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
