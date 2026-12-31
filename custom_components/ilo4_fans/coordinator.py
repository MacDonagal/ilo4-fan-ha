"""Lecture périodique de l'iLO et sécurité thermique."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import IloAuthError, IloClient, IloError, Thermal
from .const import (
    CONF_CPU,
    CONF_INTERVAL,
    CONF_MARGIN,
    DEFAULT_CPU,
    DEFAULT_INTERVAL,
    DEFAULT_MARGIN,
    DOMAIN,
    LOST_AFTER,
    MAX_SPEED,
    MODE_LOCK,
    MODE_MIN,
)

_LOGGER = logging.getLogger(__name__)

type IloConfigEntry = ConfigEntry[IloCoordinator]


class IloCoordinator(DataUpdateCoordinator[Thermal]):
    """Lit l'iLO, et force les ventilateurs à 100 % en cas de danger."""

    config_entry: IloConfigEntry

    def __init__(self, hass: HomeAssistant, entry: IloConfigEntry, client: IloClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)
            ),
        )
        self.client = client
        self.floor: int | None = None  # dernier plancher uniforme demandé
        self.danger: str | None = None  # raison du danger en cours
        self.emergency = False  # reste vrai jusqu'à un réglage manuel
        self.forced = False  # l'iLO a bien accepté le passage à 100 %
        self._handled = False  # ce danger a déjà déclenché le 100 %
        self._last_ok = hass.loop.time()
        self._lost = False  # l'absence de températures a déjà été signalée
        self._fan_count = 0

    async def _async_update_data(self) -> Thermal:
        try:
            data = await self.client.fetch()
        except IloError as err:
            await self._no_temperatures()
            if isinstance(err, IloAuthError):
                if self.data is None:
                    raise ConfigEntryAuthFailed(str(err)) from err
                # ConfigEntryAuthFailed arrêterait les lectures, donc aussi la
                # sécurité thermique : on demande les identifiants et on continue.
                self.config_entry.async_start_reauth(self.hass)
            raise UpdateFailed(str(err)) from err

        if data.fans:
            self._fan_count = len(data.fans)
        if data.worst is None:
            await self._no_temperatures()
        else:
            self._last_ok = self.hass.loop.time()
            if self._lost:
                self._lost = False
                persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_lost")
            await self._check(self._find_danger(data))
        return data

    async def _no_temperatures(self) -> None:
        """Prévient après LOST_AFTER, sans toucher aux ventilateurs."""
        if self.danger:  # surchauffe déjà mesurée : réessaie si le 100 % a échoué
            await self._check(self.danger)
        if self._lost or self.hass.loop.time() - self._last_ok < LOST_AFTER:
            return
        self._lost = True
        persistent_notification.async_create(
            self.hass,
            f"Aucune température depuis {LOST_AFTER // 60} min : la sécurité thermique est "
            "aveugle. La vitesse des ventilos n'a pas été changée.",
            "iLO : températures indisponibles",
            f"{DOMAIN}_lost",
        )

    def _find_danger(self, data: Thermal) -> str | None:
        options = self.config_entry.options
        worst = data.worst
        if worst and worst.margin < options.get(CONF_MARGIN, DEFAULT_MARGIN):
            return f"{worst.name} à {worst.value:g} °C (critique à {worst.critical:g} °C)"
        if data.hottest_cpu and data.hottest_cpu > options.get(CONF_CPU, DEFAULT_CPU):
            return f"CPU à {data.hottest_cpu:g} °C"
        return None

    async def _check(self, danger: str | None) -> None:
        self.danger = danger
        if danger is None:
            self._handled = False
            if not self.forced:  # le 100 % n'a jamais pu être posé : rien à débloquer
                self.emergency = False
            return
        if self._handled or not self._fan_count:
            return
        self.emergency = True
        self.forced = False
        try:
            await self.client.set_speeds([MAX_SPEED] * self._fan_count, MODE_LOCK)
        except IloError as err:
            # _handled reste faux : nouvel essai à la prochaine lecture
            _LOGGER.error("Urgence thermique, passage à 100 %% impossible : %s", err)
            message = f"{danger}. ÉCHEC du passage des ventilos à 100 % : {err}"
        else:
            self._handled = self.forced = True
            message = f"{danger}. Ventilos forcés à 100 %, à débloquer après refroidissement."
        persistent_notification.async_create(
            self.hass, message, "Serveur en surchauffe", f"{DOMAIN}_emergency"
        )

    async def async_set_speeds(self, speeds: list[int], mode: str = MODE_MIN) -> None:
        """Applique une vitesse par ventilateur (une seule valeur = tous)."""
        count = self._fan_count
        if len(speeds) == 1:
            speeds = speeds * count
        if not count or len(speeds) != count:
            raise HomeAssistantError(f"Il faut 1 ou {count} vitesses, reçu {len(speeds)}")
        if self.danger and min(speeds) < MAX_SPEED:
            raise HomeAssistantError(f"Refusé, urgence thermique en cours : {self.danger}")
        try:
            await self.client.set_speeds(speeds, mode)
        except IloError as err:
            raise HomeAssistantError(str(err)) from err
        self.floor = speeds[0] if mode == MODE_MIN and len(set(speeds)) == 1 else None
        if not self.danger:
            self.emergency = False
        await self._after_command()

    async def async_unlock(self) -> None:
        """Rend la main à l'iLO (un plancher « min » reste en place)."""
        try:
            await self.client.unlock()
        except IloError as err:
            raise HomeAssistantError(str(err)) from err
        self.emergency = False
        await self._after_command()

    async def _after_command(self) -> None:
        self.async_update_listeners()
        await self.async_request_refresh()
