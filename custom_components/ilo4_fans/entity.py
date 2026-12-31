"""Base commune des entités."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import IloCoordinator


class IloEntity(CoordinatorEntity[IloCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: IloCoordinator, platform: str, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # Mêmes identifiants que l'ancien package YAML : dashboards conservés
        self.entity_id = f"{platform}.ilo_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="iLO",
            manufacturer="HP",
            model="iLO4",
            configuration_url=f"https://{entry.data['host']}",
        )
