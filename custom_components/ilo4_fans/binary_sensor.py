"""Urgence thermique."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import IloConfigEntry, IloCoordinator
from .entity import IloEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IloConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([EmergencySensor(entry.runtime_data)])


class EmergencySensor(IloEntity, BinarySensorEntity):
    """Allumé du début du danger jusqu'au prochain réglage manuel."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: IloCoordinator) -> None:
        super().__init__(coordinator, "binary_sensor", "thermal_emergency")

    @property
    def available(self) -> bool:
        return True  # doit rester lisible quand l'iLO ne répond plus

    @property
    def is_on(self) -> bool:
        return self.coordinator.emergency

    @property
    def extra_state_attributes(self) -> dict:
        return {"reason": self.coordinator.danger, "fans_forced": self.coordinator.forced}
