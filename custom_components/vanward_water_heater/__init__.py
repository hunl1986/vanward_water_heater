"""万和热水器 Home Assistant 自定义集成.

运行时的两条通道：

* **云端 websocket**（``vanward_ws.py``）：手机号 + 密码登录后自动拿到设备信息，
  负责状态推送与开关 / 调温控制，不需要任何签名；
* **局域网 UDP 7799**（``udp_listener.py``）：设备在局域网广播的报文，
  补充当前水温、进水温度等本地实时数据；
* **MQTT**（``mqtt_client.py``）：第 3 屏填写服务器后启用，负责状态发布与
  Home Assistant 自动发现；服务器地址留空则不启用。
"""
from __future__ import annotations

import json
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType
import homeassistant.helpers.config_validation as cv

from .const import (  # noqa: F401 - 常量集中定义，统一在这里导出给各平台使用
    CONF_ALIAS,
    CONF_COMMANDS,
    CONF_DEVICE_ID,
    CONF_DEVICE_TYPE,
    CONF_MODEL,
    CONF_MOBILE,
    CONF_NAMESPACE,
    CONF_SW_VERSION,
    CONF_USER_ID,
    DOMAIN,
    TOPIC_MODE_CMD,
    TOPIC_SENSOR_DQSW,
    TOPIC_SENSOR_JSWD,
    TOPIC_SENSOR_KGZT,
    TOPIC_SENSOR_SDWD,
    TOPIC_SENSOR_SSCS,
    TOPIC_SENSOR_SSHQ,
    TOPIC_SENSOR_XHZT,
    TOPIC_SENSOR_ZHQL,
    TOPIC_SENSOR_ZHSL,
    TOPIC_SWITCH_38,
    TOPIC_SWITCH_42,
    TOPIC_TEMP_CMD,
    UDP_PORT,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.CLIMATE, Platform.SENSOR, Platform.BUTTON]

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


def build_device_info(entry_data: dict[str, Any]) -> dict[str, Any]:
    """按选中的设备生成 DeviceInfo，让 HA 里显示真实别名与型号."""
    device_id = str(entry_data.get(CONF_DEVICE_ID) or "wanghe101")
    device_type = str(entry_data.get(CONF_DEVICE_TYPE) or "").strip()
    model = str(entry_data.get(CONF_MODEL) or "").strip()
    info: dict[str, Any] = {
        "identifiers": {(DOMAIN, device_id)},
        "name": entry_data.get(CONF_ALIAS) or device_type or "万和热水器",
        "manufacturer": "Vanward 万和",
        # 型号一栏带上设备类型，HA 里能直接看出是热水器还是抽油烟机
        "model": " ".join(part for part in (device_type, model) if part)
        or "燃气热水器",
    }
    if entry_data.get(CONF_SW_VERSION):
        info["sw_version"] = entry_data[CONF_SW_VERSION]
    return info


def entity_unique_id(entry_data: dict[str, Any], suffix: str) -> str:
    """实体 unique_id：同一台设备用 DeviceId 前缀，可同时添加多台设备."""
    device_id = str(entry_data.get(CONF_DEVICE_ID) or "")
    prefix = device_id[-12:] if device_id else "wanghe"
    return f"{prefix}_{suffix}"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Vanward Water Heater component."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Vanward Water Heater from a config entry."""
    from .mqtt_client import (
        MQTTClient,
        SIGNAL_COMMAND_RECEIVED,
        SIGNAL_STATE_UPDATE,
    )
    from .state_store import VanwardStateStore
    from .udp_listener import UDPListener
    from .vanward_cloud import VanwardCloudClient
    from .vanward_payload import VanwardCommandSet
    from .vanward_ws import VanwardWSClient

    hass.data.setdefault(DOMAIN, {})

    # MQTT 服务器（第 3 屏填写过才启用），恢复原来的状态发布与自动发现
    mqtt_client = None
    if entry.data.get(CONF_HOST):
        mqtt_client = MQTTClient(
            hass,
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
            entry.data.get(CONF_USERNAME, ""),
            entry.data.get(CONF_PASSWORD, ""),
        )
        await hass.async_add_executor_job(mqtt_client.connect)
        await hass.async_add_executor_job(
            _send_discovery_configs, mqtt_client, entry.data
        )
        _LOGGER.info(
            "MQTT 已启用：%s:%s",
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
        )
    else:
        _LOGGER.info("未配置 MQTT 服务器，状态只走云端 websocket 与局域网 UDP")

    # 局域网 UDP 状态（没有 MQTT 也能单独工作）
    udp_listener = UDPListener(hass, mqtt_client)
    await hass.async_add_executor_job(udp_listener.start)

    # 云端 websocket：登录后负责状态推送与控制（实体建好之后再连，
    # 这样首包状态一定有人接）
    ws_client: VanwardWSClient | None = None
    if entry.data.get(CONF_MOBILE) and entry.data.get(CONF_DEVICE_ID):
        ws_client = VanwardWSClient(hass, entry.data)
        _LOGGER.info(
            "万和云通道准备就绪：%s（%s）",
            entry.data.get(CONF_ALIAS) or entry.title,
            entry.data.get(CONF_DEVICE_ID),
        )
    else:
        _LOGGER.warning(
            "配置条目里没有手机号 / 设备号，云端通道未启动；"
            "开关与调温将不可用，请删除集成后重新添加"
        )

    # 旧版 voiceControl 指令集（只在老配置里存在，作为兜底）
    command_set = VanwardCommandSet.from_entry_data(entry.data)
    cloud_client = VanwardCloudClient(hass, command_set)

    # 共享的开关状态记录：温度快捷按钮据此判断要不要下发调温指令
    state_store = VanwardStateStore()
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_STATE_UPDATE, state_store.handle_state_update)
    )
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_COMMAND_RECEIVED, state_store.handle_command)
    )

    hass.data[DOMAIN][entry.entry_id] = {
        "mqtt_client": mqtt_client,
        "udp_listener": udp_listener,
        "cloud_client": cloud_client,
        "ws_client": ws_client,
        "state_store": state_store,
        "device_info": build_device_info(entry.data),
        "entry_data": dict(entry.data),
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if ws_client is not None:
        await ws_client.async_start()

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """把旧配置升级到 v3：登录方式改为手机号 + 密码，需要重新添加."""
    if entry.version < 3:
        hass.config_entries.async_update_entry(entry, version=3)
        if not entry.data.get(CONF_MOBILE):
            _LOGGER.warning(
                "旧配置已升级到 v3，但里面没有手机号 / 密码，云端通道不会启动；"
                "请删除该集成后重新添加（只需手机号、密码和选一台设备）"
            )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        ws_client = data.get("ws_client")
        if ws_client is not None:
            await ws_client.async_stop()
        data["udp_listener"].stop()
        mqtt_client = data.get("mqtt_client")
        if mqtt_client is not None:
            mqtt_client.disconnect()

    return unload_ok


def _send_discovery_configs(mqtt_client, entry_data: dict[str, Any] | None = None) -> None:
    """发送MQTT发现配置（第 3 屏填了 MQTT 服务器才调用）."""
    import time

    entry_data = entry_data or {}
    time.sleep(2)  # 等待MQTT连接建立

    device_info = {
        "identifiers": [str(entry_data.get(CONF_DEVICE_ID) or "wanghe101")],
        "name": entry_data.get(CONF_ALIAS) or "万和热水器",
        "manufacturer": "Vanward 万和",
        "model": " ".join(
            part
            for part in (
                str(entry_data.get(CONF_DEVICE_TYPE) or "").strip(),
                str(entry_data.get(CONF_MODEL) or "").strip(),
            )
            if part
        )
        or "燃气热水器",
    }

    climate_config = {
        "name": "万和热水器",
        "modes": ["off", "heat"],
        "temperature_command_topic": TOPIC_TEMP_CMD,
        "temperature_state_topic": TOPIC_TEMP_CMD,
        "mode_command_topic": TOPIC_MODE_CMD,
        "mode_state_topic": TOPIC_MODE_CMD,
        "unique_id": "wh100",
        "device": device_info,
        "state_off": "OFF",
        "payload_off": "OFF",
        "min_temp": 30,
        "max_temp": 48,
        "step": 1,
        "initial": 42,
    }
    mqtt_client.publish("homeassistant/climate/wanghe/config", json.dumps(climate_config), retain=True)

    # 旧的快捷温度开关发现配置：v1.0.9 起 38/42 改为按钮（button.py），
    # 这里用空的 retain 消息删除旧的 MQTT 开关实体，避免升级后残留两个开关
    for legacy_topic in (
        "homeassistant/switch/wanghe_switch_38/config",
        "homeassistant/switch/wanghe_switch_42/config",
        TOPIC_SWITCH_38,
        TOPIC_SWITCH_42,
    ):
        mqtt_client.publish(legacy_topic, "", retain=True)

    sensors = [
        ("wanghe_sensor_kgzt", "开关状态", None, None),
        ("wanghe_sensor_sdwd", "设定温度", "°C", "temperature"),
        ("wanghe_sensor_jswd", "进水温度", "°C", "temperature"),
        ("wanghe_sensor_dqsw", "当前水温", "°C", "temperature"),
        ("wanghe_sensor_xhzt", "巡航状态", None, None),
        ("wanghe_sensor_sscs", "实时产水", "L", "water"),
        ("wanghe_sensor_zhsl", "总耗水量", "m³", "water"),
        ("wanghe_sensor_sshq", "实时耗气", "m³", "gas"),
        ("wanghe_sensor_zhql", "总耗气量", "m³", "gas"),
    ]

    unique_ids = ["wh103", "wh104", "wh105", "wh106", "wh107", "wh108", "wh109", "wh110", "wh111"]

    for idx, (sensor_id, name, unit, device_class) in enumerate(sensors):
        config = {
            "name": name,
            "command_topic": f"homeassistant/sensor/{sensor_id}/set",
            "state_topic": f"homeassistant/sensor/{sensor_id}/state",
            "unique_id": unique_ids[idx],
            "device": device_info,
        }
        if unit:
            config["unit_of_measurement"] = unit
        if device_class:
            config["device_class"] = device_class
        mqtt_client.publish(f"homeassistant/sensor/{sensor_id}/config", json.dumps(config), retain=True)

    time.sleep(0.5)
    mqtt_client.publish(TOPIC_TEMP_CMD, "42", retain=True)
    mqtt_client.publish(TOPIC_MODE_CMD, "off", retain=True)