"""Capteurs : ventilateurs et températures."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import Thermal
from .coordinator import IloConfigEntry, IloCoordinator
from .entity import IloEntity


@dataclass(frozen=True, kw_only=True)
class IloSensorDescription(SensorEntityDescription):
    value: Callable[[Thermal], float | str | None]


def _percent(key: str, icon: str, value: Callable) -> IloSensorDescription:
    return IloSensorDescription(
        key=key,
        icon=icon,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=value,
    )


def _celsius(key: str, value: Callable, icon: str | None = None) -> IloSensorDescription:
    return IloSensorDescription(
        key=key,
        icon=icon,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=value,
    )


def _margin(data: Thermal) -> float | None:
    return data.worst.margin if data.worst else None


def _hottest(data: Thermal) -> str | None:
    if (worst := data.worst) is None:
        return None
    return f"{worst.name} {worst.value:g}/{worst.critical:g}°C"


SENSORS = (
    _percent("fans_average", "mdi:fan", lambda d: d.average),
    _percent("fans_max", "mdi:fan-chevron-up", lambda d: d.maximum),
    _celsius("inlet_temperature", lambda d: d.inlet),
    _celsius("hottest_cpu", lambda d: d.hottest_cpu),
    _celsius("raid_controller_temperature", lambda d: d.raid),
    _celsius("thermal_margin", _margin, "mdi:thermometer-alert"),
    IloSensorDescription(key="hottest_sensor", icon="mdi:thermometer-high", value=_hottest),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IloConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [IloSensor(coordinator, description) for description in SENSORS]
        + [FanSensor(coordinator, index) for index in range(len(coordinator.data.fans))]
    )


class IloSensor(IloEntity, SensorEntity):
    entity_description: IloSensorDescription

    def __init__(self, coordinator: IloCoordinator, description: IloSensorDescription) -> None:
        super().__init__(coordinator, "sensor", description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | str | None:
        return self.entity_description.value(self.coordinator.data)


class FanSensor(IloEntity, SensorEntity):
    _attr_icon = "mdi:fan"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: IloCoordinator, index: int) -> None:
        super().__init__(coordinator, "sensor", f"fan_{index + 1}")
        self._index = index
        self._attr_translation_key = "fan"
        self._attr_translation_placeholders = {"number": str(index + 1)}

    @property
    def native_value(self) -> int | None:
        fans = self.coordinator.data.fans
        return fans[self._index].speed if self._index < len(fans) else None

    @property
    def extra_state_attributes(self) -> dict:
        fans = self.coordinator.data.fans
        healthy = fans[self._index].healthy if self._index < len(fans) else None
        return {"fan_index": self._index, "healthy": healthy}
