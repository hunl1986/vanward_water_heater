"""UDP Listener for Vanward Water Heater status data."""
from __future__ import annotations

import json
import logging
import socket
import threading
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import (
    DOMAIN,
    TOPIC_SENSOR_KGZT,
    TOPIC_SENSOR_SDWD,
    TOPIC_SENSOR_JSWD,
    TOPIC_SENSOR_DQSW,
    TOPIC_SENSOR_XHZT,
    TOPIC_SENSOR_SSCS,
    TOPIC_SENSOR_ZHSL,
    TOPIC_SENSOR_SSHQ,
    TOPIC_SENSOR_ZHQL,
)
from .mqtt_client import SIGNAL_STATE_UPDATE

_LOGGER = logging.getLogger(__name__)

# UDP数据包状态字段索引
INDEX_SWITCH = 1          # 开关状态
INDEX_CRUISE_MODE = 2     # 巡航模式
INDEX_SET_TEMP = 3        # 设定温度
INDEX_CURRENT_TEMP = 10   # 当前水温
INDEX_REAL_TIME_GAS = 12  # 实时耗气
INDEX_REAL_TIME_WATER = 13# 实时产水
INDEX_INLET_TEMP = 14     # 进水温度
INDEX_TOTAL_WATER = 16    # 总耗水量
INDEX_TOTAL_GAS = 17      # 总耗气量


class UDPListener:
    """UDP listener for water heater status broadcasts."""

    def __init__(self, hass: HomeAssistant, mqtt_client=None) -> None:
        """Initialize UDP listener（mqtt_client 可为 None，此时只走本地信号）."""
        self.hass = hass
        self.mqtt_client = mqtt_client
        self._running = False
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def _publish(self, topic: str, payload: str, retain: bool = True) -> None:
        """有 MQTT 通道时才发布（新配置默认不再依赖 MQTT）."""
        if self.mqtt_client is None:
            return
        self.mqtt_client.publish(topic, payload, retain=retain)

    def start(self) -> None:
        """Start UDP listener in background thread."""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()
        _LOGGER.info("UDP listener started on port 7799")

    def stop(self) -> None:
        """Stop UDP listener."""
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=2)
        _LOGGER.info("UDP listener stopped")

    def _listen_loop(self) -> None:
        """Main UDP listening loop."""
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind(("0.0.0.0", 7799))
            self._sock.settimeout(1.0)

            _LOGGER.debug("UDP socket bound to 0.0.0.0:7799")

            while self._running:
                try:
                    data, addr = self._sock.recvfrom(1024)
                    if data:
                        self._process_packet(data.decode("utf-8", errors="ignore"))
                except socket.timeout:
                    continue
                except Exception as e:
                    if self._running:
                        _LOGGER.debug("UDP recv error: %s", str(e))
                    time.sleep(0.5)

        except Exception as e:
            _LOGGER.error("UDP listener failed: %s", str(e))
        finally:
            if self._sock:
                self._sock.close()

    def _process_packet(self, raw_data: str) -> None:
        """Process received UDP packet and parse status data."""
        try:
            # 提取JSON部分
            start_idx = raw_data.find("{")
            end_idx = raw_data.find("}") + 1
            if start_idx < 0 or end_idx <= start_idx:
                return

            json_str = raw_data[start_idx:end_idx]
            data = json.loads(json_str)
            status = data.get("Status", [])

            if not isinstance(status, list) or len(status) < 18:
                _LOGGER.debug("Invalid status data length: %s", len(status) if isinstance(status, list) else type(status))
                return

            # 解析各个状态值
            switch_state_raw = str(status[INDEX_SWITCH])
            switch_state = "打开" if switch_state_raw == "1" else "关闭"

            cruise_mode_raw = status[INDEX_CRUISE_MODE]
            cruise_mode = self._parse_cruise_mode(cruise_mode_raw)

            set_temp = status[INDEX_SET_TEMP]
            current_temp = status[INDEX_CURRENT_TEMP]
            inlet_temp = status[INDEX_INLET_TEMP]
            real_time_water = round(status[INDEX_REAL_TIME_WATER] / 10, 2)
            real_time_gas = round(status[INDEX_REAL_TIME_GAS] / 10, 3)
            total_water = round(status[INDEX_TOTAL_WATER] / 10, 2)
            total_gas = round(status[INDEX_TOTAL_GAS] / 10, 3)

            # 发布到MQTT（没有 MQTT 通道时内部会直接跳过）
            self._publish(TOPIC_SENSOR_KGZT, switch_state)
            self._publish(TOPIC_SENSOR_SDWD, str(set_temp))
            self._publish(TOPIC_SENSOR_DQSW, str(current_temp))
            self._publish(TOPIC_SENSOR_JSWD, str(inlet_temp))
            self._publish(TOPIC_SENSOR_XHZT, cruise_mode)
            self._publish(TOPIC_SENSOR_SSCS, str(real_time_water))
            self._publish(TOPIC_SENSOR_ZHSL, str(total_water))
            self._publish(TOPIC_SENSOR_SSHQ, str(real_time_gas))
            self._publish(TOPIC_SENSOR_ZHQL, str(total_gas))

            # 同步状态到climate实体
            if switch_state == "打开":
                self._publish("homeassistant/climate/wanghe_heat/set", "heat")
            else:
                self._publish("homeassistant/climate/wanghe_heat/set", "off")

            self._publish("homeassistant/climate/wanghe/set", str(set_temp))

            # 通知实体更新
            state_data = {
                "switch": switch_state,
                "cruise_mode": cruise_mode,
                "set_temp": set_temp,
                "current_temp": current_temp,
                "inlet_temp": inlet_temp,
                "real_time_water": real_time_water,
                "real_time_gas": real_time_gas,
                "total_water": total_water,
                "total_gas": total_gas,
            }

            self.hass.loop.call_soon_threadsafe(
                async_dispatcher_send,
                self.hass,
                SIGNAL_STATE_UPDATE,
                state_data
            )

            _LOGGER.debug("Water heater status updated: %s°C, %s", current_temp, switch_state)

        except json.JSONDecodeError:
            _LOGGER.debug("Failed to parse JSON from UDP packet")
        except Exception as e:
            _LOGGER.error("Error processing UDP packet: %s", str(e))

    def _parse_cruise_mode(self, mode: int) -> str:
        """Parse cruise mode value to human readable string."""
        mode_map = {
            0: "未巡航",
            1: "全天候",
            16: "E享巡航",
            17: "全天候E享巡航",
            32: "水增压",
            48: "E享水增压",
            64: "点动",
            80: "点动E享",
            128: "单巡航",
            144: "E享单巡航",
            160: "单巡航水增压",
            176: "E享单巡航水增压",
            192: "点动单巡航",
            208: "单巡航点动E享",
        }
        return mode_map.get(mode, f"未知模式({mode})")
