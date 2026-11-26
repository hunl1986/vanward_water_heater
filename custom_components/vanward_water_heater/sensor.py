"""Sensor platform for Vanward Water Heater."""
from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo

from . import DOMAIN
from .mqtt_client import SIGNAL_STATE_UPDATE

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Vanward Water Heater sensors."""
    entities = [
        VanwardSwitchSensor(hass, entry.entry_id),
        VanwardSetTempSensor(hass, entry.entry_id),
        VanwardCurrentTempSensor(hass, entry.entry_id),
        VanwardInletTempSensor(hass, entry.entry_id),
        VanwardCruiseModeSensor(hass, entry.entry_id),
        VanwardRealTimeWaterSensor(hass, entry.entry_id),
        VanwardTotalWaterSensor(hass, entry.entry_id),
        VanwardRealTimeGasSensor(hass, entry.entry_id),
        VanwardTotalGasSensor(hass, entry.entry_id),
    ]
    async_add_entities(entities)


class VanwardBaseSensor(SensorEntity):
    """Base class for Vanward sensors."""

    _attr_should_poll = False

    def __init__(self, hass, entry_id):
        """Initialize base sensor."""
        self.hass = hass
        self._entry_id = entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "wanghe101")},
            name="万和热水器",
            manufacturer="Vanward 万和",
            model="燃气热水器",
        )

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_STATE_UPDATE,
                self._handle_state_update
            )
        )

    @callback
    def _handle_state_update(self, state: dict) -> None:
        """Handle state update - override in subclasses."""
        raise NotImplementedError


class VanwardSwitchSensor(VanwardBaseSensor):
    """Switch status sensor."""

    _attr_name = "开关状态"
    _attr_unique_id = "wh103"
    _attr_icon = "mdi:power"

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = "关闭"

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "switch" in state:
            self._attr_native_value = state["switch"]
            self.async_write_ha_state()


class VanwardSetTempSensor(VanwardBaseSensor):
    """Set temperature sensor."""

    _attr_name = "设定温度"
    _attr_unique_id = "wh104"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = 42

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "set_temp" in state:
            self._attr_native_value = float(state["set_temp"])
            self.async_write_ha_state()


class VanwardCurrentTempSensor(VanwardBaseSensor):
    """Current water temperature sensor."""

    _attr_name = "当前水温"
    _attr_unique_id = "wh106"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "current_temp" in state:
            self._attr_native_value = float(state["current_temp"])
            self.async_write_ha_state()


class VanwardInletTempSensor(VanwardBaseSensor):
    """Inlet water temperature sensor."""

    _attr_name = "进水温度"
    _attr_unique_id = "wh105"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "inlet_temp" in state:
            self._attr_native_value = float(state["inlet_temp"])
            self.async_write_ha_state()


class VanwardCruiseModeSensor(VanwardBaseSensor):
    """Cruise mode sensor."""

    _attr_name = "巡航状态"
    _attr_unique_id = "wh107"
    _attr_icon = "mdi:water-pump"

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = "未巡航"

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "cruise_mode" in state:
            self._attr_native_value = state["cruise_mode"]
            self.async_write_ha_state()


class VanwardRealTimeWaterSensor(VanwardBaseSensor):
    """Real-time water production sensor."""

    _attr_name = "实时产水"
    _attr_unique_id = "wh108"
    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_native_unit_of_measurement = "L"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "real_time_water" in state:
            self._attr_native_value = state["real_time_water"]
            self.async_write_ha_state()


class VanwardTotalWaterSensor(VanwardBaseSensor):
    """Total water consumption sensor."""

    _attr_name = "总耗水量"
    _attr_unique_id = "wh109"
    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "total_water" in state:
            self._attr_native_value = state["total_water"]
            self.async_write_ha_state()


class VanwardRealTimeGasSensor(VanwardBaseSensor):
    """Real-time gas consumption sensor."""

    _attr_name = "实时耗气"
    _attr_unique_id = "wh110"
    _attr_device_class = SensorDeviceClass.GAS
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "real_time_gas" in state:
            self._attr_native_value = state["real_time_gas"]
            self.async_write_ha_state()


class VanwardTotalGasSensor(VanwardBaseSensor):
    """Total gas consumption sensor."""

    _attr_name = "总耗气量"
    _attr_unique_id = "wh111"
    _attr_device_class = SensorDeviceClass.GAS
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, hass, entry_id):
        super().__init__(hass, entry_id)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "total_gas" in state:
            self._attr_native_value = state["total_gas"]
            self.async_write_ha_state()
