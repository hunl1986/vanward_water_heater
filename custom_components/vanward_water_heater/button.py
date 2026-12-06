"""Button platform: 温度设置38度 / 温度设置42度 快捷按钮.

按下时先看热水器状态：处于加热（打开）状态才下发对应温度指令；
热水器关闭或状态未知时不做任何操作。
"""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DOMAIN

_LOGGER = logging.getLogger(__name__)

# 快捷温度（与 vanward_payload.py 里的指令 key 一致）
PRESET_TEMPERATURES: tuple[str, ...] = ("38", "42")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Vanward Water Heater preset buttons."""
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            VanwardPresetButton(
                data["cloud_client"],
                data["state_store"],
                entry.entry_id,
                temperature,
            )
            for temperature in PRESET_TEMPERATURES
        ]
    )


class VanwardPresetButton(ButtonEntity):
    """一键设置到指定温度的按钮."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_icon = "mdi:water-thermometer"

    def __init__(self, cloud_client, state_store, entry_id: str, temperature: str) -> None:
        """Initialize preset button."""
        self.cloud_client = cloud_client
        self.state_store = state_store
        self._entry_id = entry_id
        self._temperature = temperature
        # 与旧开关的 unique_id（wh138 / wh142）区分开，避免实体注册表冲突
        self._attr_unique_id = f"wh_button_{temperature}"
        self._attr_name = f"温度设置{temperature}度"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "wanghe101")},
            name="万和热水器",
            manufacturer="Vanward 万和",
            model="燃气热水器",
        )

    async def async_press(self) -> None:
        """按下按钮：开机状态才调温，关机状态什么都不做."""
        if not self.state_store.is_on:
            reason = "已关闭" if self.state_store.known else "状态未知（还没收到热水器报文）"
            _LOGGER.info(
                "热水器%s，忽略「温度设置%s度」按钮", reason, self._temperature
            )
            return

        # 温度指令以 HTTP POST 发送到万和云 voiceControl 接口
        self.cloud_client.send_temperature(int(self._temperature))
        _LOGGER.info("按钮触发：设置温度 %s°C", self._temperature)