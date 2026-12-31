"""iLO4 Fan Controller : ventilateurs et températures d'un iLO4 (fan hack)."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .client import IloClient
from .const import (
    DOMAIN,
    MAX_SPEED,
    MIN_SPEED,
    MODE_LOCK,
    MODE_MIN,
    PLATFORMS,
    SERVICE_SET_SPEEDS,
    SERVICE_UNLOCK,
)
from .coordinator import IloConfigEntry, IloCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SPEED = vol.All(vol.Coerce(int), vol.Range(min=MIN_SPEED, max=MAX_SPEED))
SET_SPEEDS_SCHEMA = vol.Schema(
    {
        vol.Required("speeds"): vol.All(cv.ensure_list, vol.Length(min=1), [SPEED]),
        vol.Optional("mode", default=MODE_MIN): vol.In([MODE_MIN, MODE_LOCK]),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclare la carte du dashboard et les actions."""
    url = f"/{DOMAIN}/ilo4-fans-card.js"
    card = Path(__file__).parent / "frontend" / "ilo4-fans-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(url, str(card), True)])
    version = (await async_get_integration(hass, DOMAIN)).version
    add_extra_js_url(hass, f"{url}?v={version}")

    def coordinator() -> IloCoordinator:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("L'intégration iLO4 n'est pas chargée")
        return entries[0].runtime_data

    async def set_speeds(call: ServiceCall) -> None:
        await coordinator().async_set_speeds(call.data["speeds"], call.data["mode"])

    async def unlock(call: ServiceCall) -> None:
        await coordinator().async_unlock()

    hass.services.async_register(DOMAIN, SERVICE_SET_SPEEDS, set_speeds, SET_SPEEDS_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_UNLOCK, unlock, vol.Schema({}))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IloConfigEntry) -> bool:
    client = IloClient(
        async_get_clientsession(hass, verify_ssl=False),  # certificat auto-signé
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    coordinator = IloCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IloConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
