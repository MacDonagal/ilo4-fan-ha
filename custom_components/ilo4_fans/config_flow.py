"""Configuration depuis l'interface."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .client import IloAuthError, IloClient, IloError
from .const import (
    CONF_CPU,
    CONF_INTERVAL,
    CONF_MARGIN,
    DEFAULT_CPU,
    DEFAULT_INTERVAL,
    DEFAULT_MARGIN,
    DOMAIN,
)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
CREDENTIALS = {vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): PASSWORD}
USER_SCHEMA = vol.Schema({vol.Required(CONF_HOST): str, **CREDENTIALS})


class IloConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> IloOptionsFlow:
        return IloOptionsFlow()

    async def _test(self, data: Mapping[str, Any]) -> dict[str, str]:
        client = IloClient(
            async_get_clientsession(self.hass, verify_ssl=False),
            data[CONF_HOST],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
        )
        try:
            await client.fetch()
        except IloAuthError:
            return {"base": "invalid_auth"}
        except IloError:
            return {"base": "cannot_connect"}
        try:
            await client.test_ssh()
        except IloAuthError:
            return {"base": "ssh_auth"}
        except IloError:
            return {"base": "ssh_failed"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip().split("://")[-1].rstrip("/")
            user_input = {**user_input, CONF_HOST: host}
            self._async_abort_entries_match({CONF_HOST: host})
            errors = await self._test(user_input)
            if not errors:
                return self.async_create_entry(title=f"iLO {host}", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            errors = await self._test({**entry.data, **user_input})
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(CREDENTIALS), {CONF_USERNAME: entry.data[CONF_USERNAME]}
            ),
            errors=errors,
        )


class IloOptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema(
            {
                vol.Required(CONF_MARGIN, default=DEFAULT_MARGIN): vol.All(
                    vol.Coerce(int), vol.Range(min=5, max=40)
                ),
                vol.Required(CONF_CPU, default=DEFAULT_CPU): vol.All(
                    vol.Coerce(int), vol.Range(min=50, max=95)
                ),
                vol.Required(CONF_INTERVAL, default=DEFAULT_INTERVAL): vol.All(
                    vol.Coerce(int), vol.Range(min=15, max=120)
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options),
        )
