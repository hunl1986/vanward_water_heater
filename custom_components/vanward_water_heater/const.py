"""万和热水器集成的常量（不依赖 Home Assistant，便于单独校验）."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "vanward_water_heater"

# ---------------------------------------------------------------- 云端接口
# 账号登录（手机号 + 明文密码）
LOGIN_URL: Final = "https://rubyapi.vanward.com/api/user/login"
# token 续期（ws 连上之后旧 token 失效，重连前用它换新 token）
AUTO_LOGIN_URL: Final = "https://rubyapi.vanward.com/api/user/autoLogin"
# websocket 设备通道（域名由登录响应的 Domain 字段给出）
WS_PORT: Final = 2301
WS_PATH: Final = "/ws"
WS_DEFAULT_DOMAIN: Final = "rubyusercomet.vanward.com"

# websocket 操作码（5 字节头：1 字节操作码 + 大端 int32 负载长度）
OP_LOGIN: Final = 0x00          # 登录，payload {"Id": uuid, "Token": token}
OP_UPDATE: Final = 0x04         # 写设备状态
OP_HEARTBEAT: Final = 0x0A      # 心跳（空负载）
OP_STATUS_REPORT: Final = 0x22  # 设备状态推送
OP_DEVICE_HEARTBEAT: Final = 0x23  # 设备心跳

# 心跳间隔（服务端空闲 60 秒会断开，留点余量）
HEARTBEAT_INTERVAL: Final = 45

# ---------------------------------------------------------------- 配置项
# 账号与设备信息（添加集成时自动获得，用户不需要手填）
CONF_MOBILE: Final = "mobile"
# 万和账号密码单独存，避免和 MQTT 的 password 字段撞名
CONF_ACCOUNT_PASSWORD: Final = "account_password"
CONF_UUID: Final = "uuid"
CONF_TOKEN: Final = "token"
CONF_WS_DOMAIN: Final = "ws_domain"
CONF_DEVICE_ID: Final = "device_id"
CONF_ALIAS: Final = "alias"
CONF_MODEL: Final = "model"
CONF_SERIES: Final = "series"
CONF_SW_VERSION: Final = "sw_version"
CONF_DEVICE_TYPE: Final = "device_type"

# 旧版（voiceControl 签名）配置字段，仅用于兼容老配置条目
CONF_USER_ID: Final = "user_id"
CONF_NAMESPACE: Final = "namespace"
CONF_COMMANDS: Final = "commands"

# ---------------------------------------------------------------- 本地通道
# UDP 监听端口（接收热水器状态广播）
UDP_PORT: Final = 7799

# MQTT 主题（旧配置条目仍在用，新配置不再依赖 MQTT）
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