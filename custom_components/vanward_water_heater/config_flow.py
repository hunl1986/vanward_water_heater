"""Config flow for Vanward Water Heater integration.

添加集成分四屏：

1. ``user``      ：MQTT 服务器地址 / 端口 / 用户名 / 密码（连接成功才进入下一屏）；
2. ``api``       ：第 1/3 步 —— USER_ID、DEVICE_ID、NAMESPACE，以及打开、关闭两条指令；
3. ``temp_low``  ：第 2/3 步 —— 30~39℃ 指令；
4. ``temp_high`` ：第 3/3 步 —— 40~48℃ 指令。
"""
from __future__ import annotations

import logging
import re
import socket
import time
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_NAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv

from .const import (
    CONF_COMMANDS,
    CONF_DEVICE_ID,
    CONF_NAMESPACE,
    CONF_USER_ID,
    DOMAIN,
)
from .vanward_payload import (
    STEP_HIGH_KEYS,
    STEP_IDENTITY_KEYS,
    STEP_LOW_KEYS,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default="127.0.0.1"): str,
        vol.Required(CONF_PORT, default=1883): cv.port,
        vol.Optional(CONF_USERNAME, default=""): str,
        vol.Optional(CONF_PASSWORD, default=""): str,
        vol.Optional(CONF_NAME, default="万和热水器"): str,
    }
)

# 输入格式校验
_ID_RE = re.compile(r"^[0-9A-Za-z_.:-]{6,64}$")
_NAMESPACE_RE = re.compile(r"^[0-9A-Za-z_.:-]{3,120}$")
_MESSAGE_ID_RE = re.compile(r"^[0-9A-Fa-f-]{12,40}$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{6,14}$")
_SIGNATURE_RE = re.compile(r"^[0-9A-Fa-f]{16,64}$")


# ---------------------------------------------------------------- 表单字段构造

def _prefill(values: dict[str, Any] | None, key: str) -> str:
    """表单回显：只回显用户刚才填过的值，没有预填默认值."""
    if values is not None and key in values:
        return str(values[key])
    return ""


def _identity_fields(values: dict[str, Any] | None = None) -> dict[Any, Any]:
    """USER_ID / DEVICE_ID / NAMESPACE 三个字段."""
    return {
        vol.Required(CONF_USER_ID, default=_prefill(values, CONF_USER_ID)): str,
        vol.Required(CONF_DEVICE_ID, default=_prefill(values, CONF_DEVICE_ID)): str,
        vol.Required(CONF_NAMESPACE, default=_prefill(values, CONF_NAMESPACE)): str,
    }


def _command_fields(
    keys: tuple[str, ...], values: dict[str, Any] | None = None
) -> dict[Any, Any]:
    """每条指令的 message_id / timestamp / signature 三个字段."""
    fields: dict[Any, Any] = {}
    for key in keys:
        for part in ("message_id", "timestamp", "signature"):
            field_key = f"{key}_{part}"
            fields[vol.Required(field_key, default=_prefill(values, field_key))] = str
    return fields


# ---------------------------------------------------------------- 校验

def _validate_identity(user_input: dict[str, Any]) -> dict[str, str]:
    """校验 USER_ID / DEVICE_ID / NAMESPACE."""
    errors: dict[str, str] = {}
    if not _ID_RE.match(str(user_input.get(CONF_USER_ID, "")).strip()):
        errors[CONF_USER_ID] = "invalid_user_id"
    if not _ID_RE.match(str(user_input.get(CONF_DEVICE_ID, "")).strip()):
        errors[CONF_DEVICE_ID] = "invalid_device_id"
    if not _NAMESPACE_RE.match(str(user_input.get(CONF_NAMESPACE, "")).strip()):
        errors[CONF_NAMESPACE] = "invalid_namespace"
    return errors


def _validate_commands(
    user_input: dict[str, Any], keys: tuple[str, ...]
) -> dict[str, str]:
    """校验每条指令的三个字段."""
    errors: dict[str, str] = {}
    for key in keys:
        message_id = str(user_input.get(f"{key}_message_id", "")).strip()
        timestamp = str(user_input.get(f"{key}_timestamp", "")).strip()
        signature = str(user_input.get(f"{key}_signature", "")).strip()

        if not _MESSAGE_ID_RE.match(message_id):
            errors[f"{key}_message_id"] = "invalid_message_id"
        if not _TIMESTAMP_RE.match(timestamp):
            errors[f"{key}_timestamp"] = "invalid_timestamp"
        if not _SIGNATURE_RE.match(signature):
            errors[f"{key}_signature"] = "invalid_signature"
    return errors


def _collect_commands(
    user_input: dict[str, Any], keys: tuple[str, ...]
) -> dict[str, dict[str, str]]:
    """把表单里的字段收成 {指令: {message_id, timestamp, signature}}."""
    return {
        key: {
            "message_id": str(user_input[f"{key}_message_id"]).strip(),
            "timestamp": str(user_input[f"{key}_timestamp"]).strip(),
            "signature": str(user_input[f"{key}_signature"]).strip(),
        }
        for key in keys
    }


def _progress_placeholders(step: int, mqtt: dict[str, Any]) -> dict[str, str]:
    """向导进度占位符."""
    return {
        "progress": f"第 {step}/3 步",
        "mqtt": f"{mqtt.get(CONF_HOST, '')}:{mqtt.get(CONF_PORT, '')}",
    }


# ---------------------------------------------------------------- MQTT 连接校验

async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect."""
    import paho.mqtt.client as mqtt

    result = {"connected": False, "error": ""}

    def test_connection():
        """在单独线程中测试连接，避免阻塞HA事件循环"""
        nonlocal result
        try:
            client_id = f"ha_vanward_test_{int(time.time() * 1000)}"
            # 兼容paho-mqtt 1.x和2.x API
            try:
                client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=client_id, clean_session=True)
            except AttributeError:
                # 旧版本paho-mqtt没有CallbackAPIVersion
                client = mqtt.Client(client_id=client_id, clean_session=True)

            def on_connect(client, userdata, flags, rc):
                if rc == 0:
                    result["connected"] = True
                else:
                    result["error"] = f"连接返回码: {rc}"

            client.on_connect = on_connect

            username = data.get(CONF_USERNAME, "").strip()
            password = data.get(CONF_PASSWORD, "").strip()
            if username:
                client.username_pw_set(username, password if password else None)

            client.connect_async(data[CONF_HOST], data[CONF_PORT], keepalive=5)
            client.loop_start()

            # 等待连接结果，最多5秒
            start = time.time()
            while time.time() - start < 5:
                if result["connected"] or result["error"]:
                    break
                time.sleep(0.1)

            client.loop_stop()
            try:
                client.disconnect()
            except Exception:
                pass

        except socket.gaierror:
            result["error"] = "无法解析主机地址，请检查IP是否正确"
        except ConnectionRefusedError:
            result["error"] = "连接被拒绝，请检查端口和MQTT服务器是否运行"
        except TimeoutError:
            result["error"] = "连接超时，请检查IP地址和网络连接"
        except OSError as e:
            result["error"] = f"网络错误: {str(e)}"
        except Exception as e:
            result["error"] = f"连接错误: {str(e)}"

    # 在线程池中执行同步连接测试，绝对不能阻塞HA事件循环
    await hass.async_add_executor_job(test_connection)

    if not result["connected"]:
        raise CannotConnect(result["error"] or "未知连接错误")

    return {"title": data.get(CONF_NAME, "万和热水器")}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Vanward Water Heater."""

    VERSION = 2

    def __init__(self) -> None:
        """初始化向导缓存."""
        self._mqtt: dict[str, Any] = {}
        self._api: dict[str, Any] = {}
        self._commands: dict[str, dict[str, str]] = {}

    # -------------------------------------------------------------- 第 0 屏：MQTT
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect as e:
                errors["base"] = "cannot_connect"
                # 传递具体错误信息给用户
                self.context["error_msg"] = str(e)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception as e:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
                self.context["error_msg"] = str(e)
            else:
                self._mqtt = dict(user_input)
                _LOGGER.info("MQTT 连接成功（%s），进入云接口参数向导", info.get("title"))
                return await self.async_step_api()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "mqtt_note": "请输入您的MQTT服务器连接信息，设备状态通过UDP 7799端口获取",
                "error_msg": self.context.get("error_msg", "未知错误"),
            },
        )

    # -------------------------------------------------------------- 第 1/3 步
    async def async_step_api(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """云接口账号信息 + 打开/关闭指令."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_identity(user_input)
            errors.update(_validate_commands(user_input, STEP_IDENTITY_KEYS))
            if not errors:
                self._api = {
                    CONF_USER_ID: str(user_input[CONF_USER_ID]).strip(),
                    CONF_DEVICE_ID: str(user_input[CONF_DEVICE_ID]).strip(),
                    CONF_NAMESPACE: str(user_input[CONF_NAMESPACE]).strip(),
                }
                self._commands.update(_collect_commands(user_input, STEP_IDENTITY_KEYS))
                return await self.async_step_temp_low()

        return self.async_show_form(
            step_id="api",
            data_schema=vol.Schema(
                {
                    **_identity_fields(user_input),
                    **_command_fields(STEP_IDENTITY_KEYS, user_input),
                }
            ),
            errors=errors,
            description_placeholders=_progress_placeholders(1, self._mqtt),
        )

    # -------------------------------------------------------------- 第 2/3 步
    async def async_step_temp_low(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """30~39℃ 指令."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_commands(user_input, STEP_LOW_KEYS)
            if not errors:
                self._commands.update(_collect_commands(user_input, STEP_LOW_KEYS))
                return await self.async_step_temp_high()

        return self.async_show_form(
            step_id="temp_low",
            data_schema=vol.Schema(_command_fields(STEP_LOW_KEYS, user_input)),
            errors=errors,
            description_placeholders=_progress_placeholders(2, self._mqtt),
        )

    # -------------------------------------------------------------- 第 3/3 步
    async def async_step_temp_high(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """40~48℃ 指令，完成后创建条目."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_commands(user_input, STEP_HIGH_KEYS)
            if not errors:
                self._commands.update(_collect_commands(user_input, STEP_HIGH_KEYS))
                data = {
                    **self._mqtt,
                    **self._api,
                    CONF_COMMANDS: dict(self._commands),
                }
                _LOGGER.info(
                    "云接口参数配置完成：%d 条温度指令", len(self._commands) - 2
                )
                return self.async_create_entry(
                    title=self._mqtt.get(CONF_NAME) or "万和热水器",
                    data=data,
                )

        return self.async_show_form(
            step_id="temp_high",
            data_schema=vol.Schema(_command_fields(STEP_HIGH_KEYS, user_input)),
            errors=errors,
            description_placeholders=_progress_placeholders(3, self._mqtt),
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""
