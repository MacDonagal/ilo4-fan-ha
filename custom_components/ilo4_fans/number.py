"""Plancher commun à tous les ventilateurs."""

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_SPEED, MIN_SPEED
from .coordinator import IloConfigEntry, IloCoordinator
from .entity import IloEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IloConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([FloorNumber(entry.runtime_data)])


class FloorNumber(IloEntity, RestoreNumber):
    """Dernier plancher demandé : l'iLO ne permet pas de le relire."""

    _attr_icon = "mdi:fan-chevron-down"
    _attr_native_min_value = MIN_SPEED
    _attr_native_max_value = MAX_SPEED
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: IloCoordinator) -> None:
        super().__init__(coordinator, "number", "fans_floor")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last and last.native_value is not None and self.coordinator.floor is None:
            self.coordinator.floor = int(last.native_value)

    @property
    def native_value(self) -> int | None:
        return self.coordinator.floor

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_speeds([int(value)])
