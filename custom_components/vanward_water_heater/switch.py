"""Switch platform for Vanward Water Heater quick temperature presets."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo

from . import DOMAIN
from .mqtt_client import SIGNAL_COMMAND_RECEIVED

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Vanward Water Heater preset switches."""
    data = hass.data[DOMAIN][entry.entry_id]
    entities = [
        VanwardPresetSwitch(hass, data["mqtt_client"], data["cloud_client"], entry.entry_id, "38"),
        VanwardPresetSwitch(hass, data["mqtt_client"], data["cloud_client"], entry.entry_id, "42"),
    ]
    async_add_entities(entities)


class VanwardPresetSwitch(SwitchEntity):
    """Quick temperature preset switch."""

    _attr_should_poll = False

    def __init__(self, hass, mqtt_client, cloud_client, entry_id, temp: str):
        """Initialize preset switch."""
        self.hass = hass
        self.mqtt_client = mqtt_client
        self.cloud_client = cloud_client
        self._entry_id = entry_id
        self._temp = temp
        self._attr_is_on = False
        self._attr_unique_id = f"wh{100 + int(temp)}"
        self._attr_name = f"温度设置{temp}度"
        self._attr_icon = "mdi:water-thermometer"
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
                SIGNAL_COMMAND_RECEIVED,
                self._handle_command
            )
        )

    def turn_on(self, **kwargs: Any) -> None:
        """Turn on preset - set temperature and turn off other preset switch."""
        self._attr_is_on = True
        # 以下两条只是同步两个预设开关的显示状态，不下发设备指令
        topic = f"homeassistant/switch/wanghe_switch_{self._temp}/set"
        self.mqtt_client.publish(topic, "ON", retain=True)

        # 温度指令以 HTTP POST 发送到万和云 voiceControl 接口
        self.cloud_client.send_temperature(int(self._temp))

        # 自动关闭另一个预设
        other_temp = "42" if self._temp == "38" else "38"
        other_topic = f"homeassistant/switch/wanghe_switch_{other_temp}/set"
        self.mqtt_client.publish(other_topic, "OFF", retain=True)

        self.async_write_ha_state()
        _LOGGER.info("Preset %s°C activated", self._temp)

    def turn_off(self, **kwargs: Any) -> None:
        """Turn off preset."""
        self._attr_is_on = False
        topic = f"homeassistant/switch/wanghe_switch_{self._temp}/set"
        self.mqtt_client.publish(topic, "OFF", retain=True)
        self.async_write_ha_state()

    @callback
    def _handle_command(self, command: dict) -> None:
        """Handle MQTT command messages."""
        topic = command.get("topic", "")
        payload = command.get("payload", "")

        my_topic = f"homeassistant/switch/wanghe_switch_{self._temp}/set"
        other_temp = "42" if self._temp == "38" else "38"
        other_topic = f"homeassistant/switch/wanghe_switch_{other_temp}/set"

        if topic == my_topic:
            if payload == "ON" and not self._attr_is_on:
                self._attr_is_on = True
                self.async_write_ha_state()
            elif payload == "OFF" and self._attr_is_on:
                self._attr_is_on = False
                self.async_write_ha_state()

        elif topic == other_topic and payload == "ON" and self._attr_is_on:
            # 另一个预设打开时，关闭自己
            self._attr_is_on = False
            self.async_write_ha_state()

        elif topic == "homeassistant/climate/wanghe/set":
            try:
                temp = int(payload)
                if temp == int(self._temp) and not self._attr_is_on:
                    self._attr_is_on = True
                    # 关闭另一个
                    other_topic_pub = f"homeassistant/switch/wanghe_switch_{other_temp}/set"
                    self.mqtt_client.publish(other_topic_pub, "OFF", retain=True)
                    self.async_write_ha_state()
                elif temp != int(self._temp) and self._attr_is_on:
                    self._attr_is_on = False
                    self.async_write_ha_state()
            except ValueError:
                pass
