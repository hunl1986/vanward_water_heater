"""万和热水器 Home Assistant 自定义集成."""
from __future__ import annotations

import logging
import json
import socket
import threading
import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_NAME,
    Platform,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.typing import ConfigType
import homeassistant.helpers.config_validation as cv

from .const import (  # noqa: F401 - 常量集中定义，统一在这里导出给各平台使用
    CONF_COMMANDS,
    CONF_DEVICE_ID,
    CONF_NAMESPACE,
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

PLATFORMS: list[Platform] = [Platform.CLIMATE, Platform.SENSOR, Platform.SWITCH]

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Vanward Water Heater component."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Vanward Water Heater from a config entry."""
    from .mqtt_client import MQTTClient
    from .udp_listener import UDPListener
    from .vanward_cloud import VanwardCloudClient
    from .vanward_payload import VanwardCommandSet

    hass.data.setdefault(DOMAIN, {})

    mqtt_host = entry.data[CONF_HOST]
    mqtt_port = entry.data[CONF_PORT]
    mqtt_username = entry.data.get(CONF_USERNAME, "")
    mqtt_password = entry.data.get(CONF_PASSWORD, "")

    # 创建MQTT客户端
    mqtt_client = MQTTClient(
        hass,
        mqtt_host,
        mqtt_port,
        mqtt_username,
        mqtt_password
    )

    # 创建UDP监听器，接收热水器状态
    udp_listener = UDPListener(hass, mqtt_client)

    # 云接口参数（USER_ID / DEVICE_ID / NAMESPACE / 各条指令的 messageId 等）来自配置条目
    command_set = VanwardCommandSet.from_entry_data(entry.data)

    # 创建云接口客户端，控制指令（开关/温度）通过 HTTP 发送到万和云
    cloud_client = VanwardCloudClient(hass, command_set)

    configured = command_set.supported_temperatures
    if command_set.user_id and command_set.device_id and command_set.namespace and configured:
        _LOGGER.info(
            "云接口参数已加载：可用温度 %s",
            ", ".join(str(item) for item in configured),
        )
    else:
        _LOGGER.warning(
            "配置条目里缺少云接口参数（USER_ID / DEVICE_ID / NAMESPACE 或指令的 messageId/timestamp/signature），"
            "开关与调温不会下发；请删除集成后按向导重新填写"
        )

    # 启动MQTT连接和UDP监听
    await hass.async_add_executor_job(mqtt_client.connect)
    await hass.async_add_executor_job(udp_listener.start)

    hass.data[DOMAIN][entry.entry_id] = {
        "mqtt_client": mqtt_client,
        "udp_listener": udp_listener,
        "cloud_client": cloud_client,
    }

    # 设置实体
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # 发送初始配置到MQTT
    await hass.async_add_executor_job(_send_discovery_configs, mqtt_client)

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """把旧配置升级到 v2：不再填充任何默认值，云接口参数需重新添加集成时填写."""
    if entry.version == 1:
        hass.config_entries.async_update_entry(entry, version=2)
        _LOGGER.warning(
            "旧配置已升级到 v2，但没有云接口参数（USER_ID / DEVICE_ID / NAMESPACE 与各条指令），"
            "开关和调温不会下发，请删除集成后按向导重新填写"
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        data["mqtt_client"].disconnect()
        data["udp_listener"].stop()

    return unload_ok


def _send_discovery_configs(mqtt_client) -> None:
    """发送MQTT发现配置，自动注册实体."""
    import paho.mqtt.publish as publish
    import time
    time.sleep(2)  # 等待MQTT连接建立

    device_info = {
        "identifiers": ["wanghe101"],
        "name": "万和热水器",
        "manufacturer": "Vanward 万和",
        "model": "燃气热水器",
    }

    # Climate 实体配置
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

    # 开关实体配置
    switch_38_config = {
        "name": "温度设置38度",
        "command_topic": TOPIC_SWITCH_38,
        "state_topic": TOPIC_SWITCH_38,
        "unique_id": "wh101",
        "device": device_info,
        "payload_on": "ON",
        "payload_off": "OFF",
        "state_on": "ON",
        "state_off": "OFF",
    }
    mqtt_client.publish("homeassistant/switch/wanghe_switch_38/config", json.dumps(switch_38_config), retain=True)

    switch_42_config = {
        "name": "温度设置42度",
        "command_topic": TOPIC_SWITCH_42,
        "state_topic": TOPIC_SWITCH_42,
        "unique_id": "wh102",
        "device": device_info,
        "payload_on": "ON",
        "payload_off": "OFF",
        "state_on": "ON",
        "state_off": "OFF",
    }
    mqtt_client.publish("homeassistant/switch/wanghe_switch_42/config", json.dumps(switch_42_config), retain=True)

    # 传感器配置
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

    # 设置初始默认值
    time.sleep(0.5)
    mqtt_client.publish(TOPIC_TEMP_CMD, "42", retain=True)
    mqtt_client.publish(TOPIC_MODE_CMD, "off", retain=True)
    mqtt_client.publish(TOPIC_SWITCH_38, "OFF", retain=True)
    mqtt_client.publish(TOPIC_SWITCH_42, "OFF", retain=True)
