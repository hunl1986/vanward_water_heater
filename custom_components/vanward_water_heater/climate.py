"""Climate platform for Vanward Water Heater."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import DOMAIN
from .mqtt_client import SIGNAL_STATE_UPDATE, SIGNAL_COMMAND_RECEIVED

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Vanward Water Heater Climate entity."""
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        VanwardWaterHeaterClimate(
            hass,
            data["mqtt_client"],
            data["cloud_client"],
            data["state_store"],
            entry.entry_id,
        )
    ])


class VanwardWaterHeaterClimate(ClimateEntity):
    """Representation of a Vanward Water Heater climate device."""

    _attr_has_entity_name = True
    _attr_name = "万和热水器"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
    )
    _attr_min_temp = 30
    _attr_max_temp = 48
    _attr_target_temperature_step = 1
    _attr_unique_id = "wh100"
    _attr_should_poll = False

    def __init__(self, hass, mqtt_client, cloud_client, state_store, entry_id):
        """Initialize the climate entity."""
        self.hass = hass
        self.mqtt_client = mqtt_client
        self.cloud_client = cloud_client
        self.state_store = state_store
        self._entry_id = entry_id
        self._hvac_mode = HVACMode.OFF
        self._target_temp = 42
        self._current_temp = None
        self._attr_device_info = {
            "identifiers": {(DOMAIN, "wanghe101")},
            "name": "万和热水器",
            "manufacturer": "Vanward 万和",
            "model": "燃气热水器",
        }

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()

        # 监听状态更新
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_STATE_UPDATE,
                self._handle_state_update
            )
        )

        # 监听命令回显
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_COMMAND_RECEIVED,
                self._handle_command
            )
        )

    @property
    def hvac_mode(self) -> HVACMode:
        """Return current HVAC mode."""
        return self._hvac_mode

    @property
    def current_temperature(self) -> float | None:
        """Return current temperature."""
        return self._current_temp

    @property
    def target_temperature(self) -> float:
        """Return target temperature."""
        return self._target_temp

    def set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target hvac mode."""
        self._apply_hvac_mode(hvac_mode)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target hvac mode (新版 HA 调用入口)."""
        self._apply_hvac_mode(hvac_mode)

    def set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        self._apply_temperature(kwargs.get(ATTR_TEMPERATURE))

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature (新版 HA 调用入口)."""
        self._apply_temperature(kwargs.get(ATTR_TEMPERATURE))

    def _apply_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """更新状态并通过云接口下发开关指令."""
        self._hvac_mode = hvac_mode
        # 同步给共享状态，温度快捷按钮据此判断是否允许调温
        self.state_store.set_power(hvac_mode == HVACMode.HEAT)
        self.async_write_ha_state()

        # 控制指令改走万和云 voiceControl 接口（请求头与请求数据取自 flows.json）
        if hvac_mode == HVACMode.HEAT:
            self.cloud_client.send_turn_on()
        else:
            self.cloud_client.send_turn_off()

        _LOGGER.info("Set water heater mode to: %s", hvac_mode)

    def _apply_temperature(self, temperature: Any) -> None:
        """更新状态并通过云接口下发温度指令."""
        if temperature is None:
            return

        self._target_temp = int(temperature)
        self.async_write_ha_state()

        # 温度指令以 HTTP POST 发送到万和云 voiceControl 接口
        self.cloud_client.send_temperature(self._target_temp)
        _LOGGER.info("Set target temperature to: %s°C", self._target_temp)

    @callback
    def _handle_state_update(self, state: dict) -> None:
        """Handle state update from UDP listener."""
        changed = False

        if "switch" in state:
            if state["switch"] == "打开" and self._hvac_mode != HVACMode.HEAT:
                self._hvac_mode = HVACMode.HEAT
                changed = True
            elif state["switch"] == "关闭" and self._hvac_mode != HVACMode.OFF:
                self._hvac_mode = HVACMode.OFF
                changed = True

        if "current_temp" in state:
            new_temp = float(state["current_temp"])
            if self._current_temp != new_temp:
                self._current_temp = new_temp
                changed = True

        if "set_temp" in state:
            new_set_temp = float(state["set_temp"])
            if self._target_temp != new_set_temp:
                self._target_temp = new_set_temp
                changed = True

        if changed:
            self.async_write_ha_state()

    @callback
    def _handle_command(self, command: dict) -> None:
        """Handle MQTT command messages."""
        topic = command.get("topic", "")
        payload = command.get("payload", "")

        if topic == "homeassistant/climate/wanghe_heat/set":
            if payload == "heat" and self._hvac_mode != HVACMode.HEAT:
                self._hvac_mode = HVACMode.HEAT
                self.async_write_ha_state()
            elif payload == "off" and self._hvac_mode != HVACMode.OFF:
                self._hvac_mode = HVACMode.OFF
                self.async_write_ha_state()

        elif topic == "homeassistant/climate/wanghe/set":
            try:
                temp = float(payload)
                if 30 <= temp <= 48 and self._target_temp != temp:
                    self._target_temp = temp
                    self.async_write_ha_state()
            except ValueError:
                pass
