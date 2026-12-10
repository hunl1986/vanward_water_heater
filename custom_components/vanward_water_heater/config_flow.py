"""Config flow for Vanward Water Heater integration.

添加集成三屏：

1. ``user``   ：万和账号的手机号 + 密码（登录成功才进入下一屏）；
2. ``device`` ：列出该账号下所有设备（别名 / 类型 / 型号 / 在线状态），
                **由用户手动选择**一台，不自动选；
3. ``mqtt``   ：MQTT 服务器设置（原来的界面），用来恢复 MQTT 状态发布与自动发现；
                服务器地址留空则跳过 MQTT。

选中设备后 uuid / token / ws 域名 / DeviceId / 型号 / 系列 / 固件版本全部自动带入，
控制指令走不需要签名的 websocket 通道。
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
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv

from .const import (
    CONF_ACCOUNT_PASSWORD,
    CONF_ALIAS,
    CONF_DEVICE_ID,
    CONF_DEVICE_TYPE,
    CONF_MODEL,
    CONF_MOBILE,
    CONF_SERIES,
    CONF_SW_VERSION,
    CONF_TOKEN,
    CONF_UUID,
    CONF_WS_DOMAIN,
    DOMAIN,
)
from .vanward_ws import (
    VanwardAuthError,
    VanwardConnectionError,
    VanwardError,
    VanwardNoDeviceError,
    async_fetch_devices,
    async_login,
)

_LOGGER = logging.getLogger(__name__)

_MOBILE_RE = re.compile(r"^1\d{10}$")


def _user_schema(mobile: str = "") -> vol.Schema:
    """第 1 屏表单；出错重显时保留已填的手机号."""
    return vol.Schema(
        {
            vol.Required(CONF_MOBILE, default=mobile): str,
            vol.Required(CONF_PASSWORD): str,
        }
    )


def _mqtt_schema(last: dict[str, Any] | None = None) -> vol.Schema:
    """第 3 屏表单；出错重显时保留刚才填过的值."""
    last = last or {}
    return vol.Schema(
        {
            vol.Optional(CONF_HOST, default=str(last.get(CONF_HOST, ""))): str,
            vol.Optional(CONF_PORT, default=last.get(CONF_PORT, 1883)): cv.port,
            vol.Optional(
                CONF_USERNAME, default=str(last.get(CONF_USERNAME, ""))
            ): str,
            vol.Optional(
                CONF_PASSWORD, default=str(last.get(CONF_PASSWORD, ""))
            ): str,
            vol.Optional(
                CONF_NAME, default=str(last.get(CONF_NAME, "万和热水器"))
            ): str,
        }
    )


def _is_water_heater(device: dict[str, Any]) -> bool:
    """判断是不是热水器类设备（燃气 / 电 / 零冷水都算）."""
    return "热水器" in str(device.get(CONF_DEVICE_TYPE) or "")


# 明确不是热水器的品类关键词（服务端没给类型时，用别名/型号排除）
_NOT_WATER_HEATER_KEYWORDS = (
    "油烟机",
    "烟机",
    "灶",
    "净水",
    "洗碗",
    "消毒柜",
    "壁挂炉",
    "采暖",
    "蒸烤",
    "集成灶",
    "热水壶",
)


def _looks_like_other_product(device: dict[str, Any]) -> bool:
    """类型为空时，靠别名 / 型号里的关键词判断是不是别的家电."""
    text = f"{device.get(CONF_ALIAS) or ''}{device.get(CONF_MODEL) or ''}"
    return any(keyword in text for keyword in _NOT_WATER_HEATER_KEYWORDS)


def _filter_water_heaters(
    devices: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """只保留热水器，返回 (保留的设备, 被排除的设备).

    本集成的实体（climate / 水温 / 巡航 / 能耗）只对热水器有意义，
    所以油烟机、壁挂炉、净水器等一律不列出来。
    类型字段为空的老固件，用别名 / 型号排掉其它品类，其余按热水器处理。
    """
    kept = [
        device
        for device in devices
        if _is_water_heater(device)
        or (
            not str(device.get(CONF_DEVICE_TYPE) or "").strip()
            and not _looks_like_other_product(device)
        )
    ]
    skipped = [device for device in devices if device not in kept]
    if kept:
        return kept, skipped
    # 一个都判断不出来时不做过滤，避免下拉框空的没法继续
    return list(devices), []


def _device_label(device: dict[str, Any]) -> str:
    """下拉框文字：别名 · 设备类型 · 型号 · 在线状态 · DeviceId 尾号."""
    alias = str(device.get(CONF_ALIAS) or "").strip() or "未命名设备"
    device_type = str(device.get(CONF_DEVICE_TYPE) or "").strip() or "未知类型"
    model = str(device.get(CONF_MODEL) or "").strip() or "未知型号"
    online = "在线" if device.get("online") else "离线"
    tail = str(device.get(CONF_DEVICE_ID) or "")[-6:]
    return f"{alias}｜{device_type}｜{model}｜{online}｜…{tail}"


class MqttConnectError(HomeAssistantError):
    """MQTT 连不上."""


async def _async_validate_mqtt(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """测试 MQTT 连接（沿用原来的实现，在线程池里跑，不阻塞事件循环）."""
    import paho.mqtt.client as mqtt

    result = {"connected": False, "error": ""}

    def test_connection() -> None:
        try:
            client_id = f"ha_vanward_test_{int(time.time() * 1000)}"
            try:
                client = mqtt.Client(
                    mqtt.CallbackAPIVersion.VERSION1,
                    client_id=client_id,
                    clean_session=True,
                )
            except AttributeError:  # 旧版 paho 没有 CallbackAPIVersion
                client = mqtt.Client(client_id=client_id, clean_session=True)

            def on_connect(client, userdata, flags, rc):
                if rc == 0:
                    result["connected"] = True
                else:
                    result["error"] = f"连接返回码: {rc}"

            client.on_connect = on_connect

            username = str(data.get(CONF_USERNAME, "") or "").strip()
            password = str(data.get(CONF_PASSWORD, "") or "").strip()
            if username:
                client.username_pw_set(username, password if password else None)

            client.connect_async(data[CONF_HOST], data[CONF_PORT], keepalive=5)
            client.loop_start()

            start = time.time()
            while time.time() - start < 5:
                if result["connected"] or result["error"]:
                    break
                time.sleep(0.1)

            client.loop_stop()
            try:
                client.disconnect()
            except Exception:  # noqa: BLE001 - 断开失败不影响判断
                pass
        except socket.gaierror:
            result["error"] = "无法解析主机地址，请检查 IP 是否正确"
        except ConnectionRefusedError:
            result["error"] = "连接被拒绝，请检查端口和 MQTT 服务器是否运行"
        except TimeoutError:
            result["error"] = "连接超时，请检查 IP 地址和网络连接"
        except OSError as err:
            result["error"] = f"网络错误: {err}"
        except Exception as err:  # noqa: BLE001 - 统一报给前端
            result["error"] = f"连接错误: {err}"

    await hass.async_add_executor_job(test_connection)

    if not result["connected"]:
        raise MqttConnectError(result["error"] or "未知连接错误")


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Vanward Water Heater."""

    VERSION = 3

    def __init__(self) -> None:
        """初始化向导缓存."""
        super().__init__()
        self._account: dict[str, Any] = {}
        self._devices: list[dict[str, Any]] = []
        self._device: dict[str, Any] = {}
        self._login_error = ""
        self._mqtt_error = ""

    # -------------------------------------------------------------- 第 1 屏：登录
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """手机号 + 密码登录，成功后列出设备."""
        errors: dict[str, str] = {}
        self._login_error = ""

        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE, "")).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))

            if not _MOBILE_RE.match(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            elif not password:
                errors[CONF_PASSWORD] = "invalid_password"
            else:
                try:
                    account = await async_login(self.hass, mobile, password)
                    devices = await async_fetch_devices(
                        self.hass,
                        account[CONF_UUID],
                        account[CONF_TOKEN],
                        account.get(CONF_WS_DOMAIN, ""),
                    )
                except VanwardAuthError as err:
                    errors["base"] = "invalid_auth"
                    self._login_error = str(err)
                except VanwardNoDeviceError as err:
                    errors["base"] = "no_device"
                    self._login_error = str(err)
                except VanwardConnectionError as err:
                    errors["base"] = "cannot_connect"
                    self._login_error = str(err)
                except VanwardError as err:
                    errors["base"] = "cannot_connect"
                    self._login_error = str(err)
                except Exception as err:  # noqa: BLE001 - 不把异常抛给前端
                    _LOGGER.exception("登录万和云失败")
                    errors["base"] = "unknown"
                    self._login_error = str(err)
                else:
                    self._account = {
                        **account,
                        CONF_ACCOUNT_PASSWORD: password,
                    }
                    # 只保留热水器，其它设备（油烟机 / 壁挂炉 …）不进下拉框
                    kept, skipped = _filter_water_heaters(devices)
                    _LOGGER.info(
                        "万和账号 %s 登录成功：云端共 %s 台设备，热水器 %s 台",
                        mobile,
                        len(devices),
                        len(kept),
                    )
                    if skipped:
                        _LOGGER.info(
                            "已隐藏非热水器设备 %s 台：%s",
                            len(skipped),
                            "、".join(
                                f"{d.get(CONF_ALIAS) or d.get(CONF_MODEL) or d[CONF_DEVICE_ID]}"
                                f"({d.get(CONF_DEVICE_TYPE) or '未知类型'})"
                                for d in skipped
                            ),
                        )
                    if not kept:
                        errors["base"] = "no_water_heater"
                        self._login_error = (
                            f"云端返回 {len(devices)} 台设备，但没有识别到热水器"
                        )
                        return self.async_show_form(
                            step_id="user",
                            data_schema=_user_schema(mobile),
                            errors=errors,
                            description_placeholders={
                                "error_msg": self._login_error,
                            },
                        )
                    self._devices = kept
                    return await self.async_step_device()

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(
                str((user_input or {}).get(CONF_MOBILE, "")).strip()
            ),
            errors=errors,
            description_placeholders={
                "error_msg": self._login_error,
            },
        )

    # -------------------------------------------------------------- 第 2 屏：选设备
    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """列出账号下的热水器，手动选一台后进入 MQTT 设置."""
        if not self._devices:
            return await self.async_step_user()

        if user_input is not None:
            device_id = str(user_input[CONF_DEVICE_ID])
            device = next(
                (item for item in self._devices if item[CONF_DEVICE_ID] == device_id),
                None,
            )
            if device is None:
                return await self.async_step_device()

            await self.async_set_unique_id(device_id)
            self._abort_if_unique_id_configured()

            self._device = device
            _LOGGER.info("已选择设备：%s", _device_label(device))
            return await self.async_step_mqtt()

        options = {
            device[CONF_DEVICE_ID]: _device_label(device) for device in self._devices
        }
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(
                {
                    # 不给默认值：下拉框一开始是空的，必须自己选一台
                    vol.Required(CONF_DEVICE_ID): vol.In(options)
                }
            ),
            description_placeholders={
                "count": str(len(options)),
                "account": str(self._account.get(CONF_MOBILE, "")),
            },
        )

    # -------------------------------------------------------------- 第 3 屏：MQTT
    async def async_step_mqtt(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """MQTT 服务器设置（留空跳过），验证通过后创建条目."""
        errors: dict[str, str] = {}
        self._mqtt_error = ""

        if user_input is not None:
            host = str(user_input.get(CONF_HOST, "") or "").strip()
            mqtt_data: dict[str, Any] = {}
            if host:
                try:
                    await _async_validate_mqtt(self.hass, user_input)
                except MqttConnectError as err:
                    errors["base"] = "mqtt_cannot_connect"
                    self._mqtt_error = str(err)
                else:
                    mqtt_data = dict(user_input)
            if not errors:
                return self._async_create_entry(mqtt_data)

        return self.async_show_form(
            step_id="mqtt",
            data_schema=_mqtt_schema(user_input),
            errors=errors,
            description_placeholders={
                "device": _device_label(self._device) if self._device else "",
                "error_msg": self._mqtt_error,
            },
        )

    # -------------------------------------------------------------- 创建条目
    def _async_create_entry(self, mqtt_data: dict[str, Any]) -> FlowResult:
        """账号 + 设备 + MQTT 全部写进配置条目."""
        device = self._device
        data = {
            **self._account,
            CONF_DEVICE_ID: device.get(CONF_DEVICE_ID, ""),
            CONF_ALIAS: device.get(CONF_ALIAS, ""),
            CONF_MODEL: device.get(CONF_MODEL, ""),
            CONF_SERIES: device.get(CONF_SERIES, ""),
            CONF_SW_VERSION: device.get(CONF_SW_VERSION, ""),
            CONF_DEVICE_TYPE: device.get(CONF_DEVICE_TYPE, ""),
            **mqtt_data,
        }
        title = (
            str(device.get(CONF_ALIAS) or "").strip()
            or str(mqtt_data.get(CONF_NAME) or "").strip()
            or str(device.get(CONF_MODEL) or "").strip()
            or "万和热水器"
        )
        _LOGGER.info(
            "配置完成：%s｜MQTT %s",
            title,
            f"{mqtt_data.get(CONF_HOST)}:{mqtt_data.get(CONF_PORT)}"
            if mqtt_data.get(CONF_HOST)
            else "未启用",
        )
        return self.async_create_entry(title=title, data=data)