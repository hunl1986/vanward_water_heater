"""万和热水器集成的常量（不依赖 Home Assistant，便于单独校验）."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "vanward_water_heater"

# UDP 监听端口（接收热水器状态广播）
UDP_PORT: Final = 7799

# 添加集成时由用户输入的云接口参数
CONF_USER_ID: Final = "user_id"
CONF_DEVICE_ID: Final = "device_id"
CONF_NAMESPACE: Final = "namespace"
CONF_COMMANDS: Final = "commands"

# MQTT 主题（现只用于状态通道）
TOPIC_TEMP_CMD: Final = "homeassistant/climate/wanghe/set"
TOPIC_MODE_CMD: Final = "homeassistant/climate/wanghe_heat/set"
TOPIC_SWITCH_38: Final = "homeassistant/switch/wanghe_switch_38/set"
TOPIC_SWITCH_42: Final = "homeassistant/switch/wanghe_switch_42/set"

# 传感器状态主题
TOPIC_SENSOR_KGZT: Final = "homeassistant/sensor/wanghe_sensor_kgzt/state"
TOPIC_SENSOR_SDWD: Final = "homeassistant/sensor/wanghe_sensor_sdwd/state"
TOPIC_SENSOR_JSWD: Final = "homeassistant/sensor/wanghe_sensor_jswd/state"
TOPIC_SENSOR_DQSW: Final = "homeassistant/sensor/wanghe_sensor_dqsw/state"
TOPIC_SENSOR_XHZT: Final = "homeassistant/sensor/wanghe_sensor_xhzt/state"
TOPIC_SENSOR_SSCS: Final = "homeassistant/sensor/wanghe_sensor_sscs/state"
TOPIC_SENSOR_ZHSL: Final = "homeassistant/sensor/wanghe_sensor_zhsl/state"
TOPIC_SENSOR_SSHQ: Final = "homeassistant/sensor/wanghe_sensor_sshq/state"
TOPIC_SENSOR_ZHQL: Final = "homeassistant/sensor/wanghe_sensor_zhql/state"
