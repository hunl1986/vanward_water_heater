"""Sensor platform for Vanward Water Heater."""
from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import DOMAIN, entity_unique_id
from .mqtt_client import SIGNAL_STATE_UPDATE

_LOGGER = logging.getLogger(__name__)

UNIT_CELSIUS = "°C"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Vanward Water Heater sensors."""
    data = hass.data[DOMAIN][entry.entry_id]
    args = (hass, entry.entry_id, data["device_info"], data["entry_data"])
    async_add_entities(
        [
            VanwardSwitchSensor(*args),
            VanwardSetTempSensor(*args),
            VanwardCurrentTempSensor(*args),
            VanwardInletTempSensor(*args),
            VanwardCruiseModeSensor(*args),
            VanwardRealTimeWaterSensor(*args),
            VanwardTotalWaterSensor(*args),
            VanwardRealTimeGasSensor(*args),
            VanwardTotalGasSensor(*args),
        ]
    )


class VanwardBaseSensor(SensorEntity):
    """Base class for Vanward sensors."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    SUFFIX = "sensor"

    def __init__(self, hass, entry_id, device_info, entry_data):
        """Initialize base sensor."""
        self.hass = hass
        self._entry_id = entry_id
        self._attr_unique_id = entity_unique_id(entry_data, self.SUFFIX)
        self._attr_device_info = device_info

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATE_UPDATE, self._handle_state_update
            )
        )

    @callback
    def _handle_state_update(self, state: dict) -> None:
        """Handle state update - override in subclasses."""
        raise NotImplementedError


class VanwardSwitchSensor(VanwardBaseSensor):
    """Switch status sensor."""

    _attr_name = "开关状态"
    _attr_icon = "mdi:power"
    SUFFIX = "kgzt"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = "关闭"

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "switch" in state:
            self._attr_native_value = state["switch"]
            self.async_write_ha_state()


class VanwardSetTempSensor(VanwardBaseSensor):
    """Set temperature sensor."""

    _attr_name = "设定温度"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UNIT_CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    SUFFIX = "sdwd"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "set_temp" in state:
            self._attr_native_value = float(state["set_temp"])
            self.async_write_ha_state()


class VanwardCurrentTempSensor(VanwardBaseSensor):
    """Current water temperature sensor."""

    _attr_name = "当前水温"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UNIT_CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    SUFFIX = "dqsw"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "current_temp" in state:
            self._attr_native_value = float(state["current_temp"])
            self.async_write_ha_state()


class VanwardInletTempSensor(VanwardBaseSensor):
    """Inlet water temperature sensor."""

    _attr_name = "进水温度"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UNIT_CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    SUFFIX = "jswd"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "inlet_temp" in state:
            self._attr_native_value = float(state["inlet_temp"])
            self.async_write_ha_state()


class VanwardCruiseModeSensor(VanwardBaseSensor):
    """Cruise mode sensor."""

    _attr_name = "巡航状态"
    _attr_icon = "mdi:water-pump"
    SUFFIX = "xhzt"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = None

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "cruise_mode" in state:
            self._attr_native_value = state["cruise_mode"]
            self.async_write_ha_state()


class VanwardRealTimeWaterSensor(VanwardBaseSensor):
    """Real-time water production sensor."""

    _attr_name = "实时产水"
    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_native_unit_of_measurement = "L"
    _attr_state_class = SensorStateClass.MEASUREMENT
    SUFFIX = "sscs"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "real_time_water" in state:
            self._attr_native_value = state["real_time_water"]
            self.async_write_ha_state()


class VanwardTotalWaterSensor(VanwardBaseSensor):
    """Total water consumption sensor."""

    _attr_name = "总耗水量"
    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    SUFFIX = "zhsl"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "total_water" in state:
            self._attr_native_value = state["total_water"]
            self.async_write_ha_state()


class VanwardRealTimeGasSensor(VanwardBaseSensor):
    """Real-time gas consumption sensor."""

    _attr_name = "实时耗气"
    _attr_device_class = SensorDeviceClass.GAS
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    SUFFIX = "sshq"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "real_time_gas" in state:
            self._attr_native_value = state["real_time_gas"]
            self.async_write_ha_state()


class VanwardTotalGasSensor(VanwardBaseSensor):
    """Total gas consumption sensor."""

    _attr_name = "总耗气量"
    _attr_device_class = SensorDeviceClass.GAS
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    SUFFIX = "zhql"

    def __init__(self, *args):
        super().__init__(*args)
        self._attr_native_value = 0

    @callback
    def _handle_state_update(self, state: dict) -> None:
        if "total_gas" in state:
            self._attr_native_value = state["total_gas"]
            self.async_write_ha_state()