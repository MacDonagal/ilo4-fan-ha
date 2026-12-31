"""Boutons : rendre la main à l'iLO, et 100 % immédiat."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_SPEED, MODE_LOCK
from .coordinator import IloConfigEntry, IloCoordinator
from .entity import IloEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IloConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([UnlockButton(entry.runtime_data), FullSpeedButton(entry.runtime_data)])


class CommandButton(IloEntity, ButtonEntity):
    @property
    def available(self) -> bool:
        return True  # le SSH peut marcher même si Redfish est tombé


class UnlockButton(CommandButton):
    _attr_icon = "mdi:fan-auto"

    def __init__(self, coordinator: IloCoordinator) -> None:
        super().__init__(coordinator, "button", "fans_unlock")

    async def async_press(self) -> None:
        await self.coordinator.async_unlock()


class FullSpeedButton(CommandButton):
    _attr_icon = "mdi:fan-alert"

    def __init__(self, coordinator: IloCoordinator) -> None:
        super().__init__(coordinator, "button", "fans_full_speed")

    async def async_press(self) -> None:
        await self.coordinator.async_set_speeds([MAX_SPEED], MODE_LOCK)
