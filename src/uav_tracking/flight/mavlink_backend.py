"""pymavlink transport backend for PX4.

Importing this module does not import pymavlink and never opens a device.
``connect()`` is the only path that loads pymavlink and creates a connection.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
import importlib
import math
from numbers import Real
from threading import Lock, RLock
import time
from typing import Any

from .backend import (
    BackendCommandError,
    BackendConnectionError,
    BackendTimeoutError,
    CommandResult,
    CommandStatus,
)
from .config import ConnectionConfig
from .types import ConnectionState, FlightState, VelocityCommand


# A 921600-baud PX4 stream can queue more than 1,000 messages during the
# three-second heartbeat window. Keep the drain finite, but large enough to
# reach a fresh heartbeat instead of declaring a healthy high-rate link stale.
_MAX_DRAIN_MESSAGES = 4096
_PX4_OFFBOARD_MAIN_MODE = 6
_VELOCITY_TYPE_MASK = 1479  # ignore position, acceleration, and yaw; use velocity + yaw-rate


class PymavlinkBackend:
    """Translate the internal backend contract to pymavlink/PX4 messages."""

    def __init__(
        self,
        connection_config: ConnectionConfig,
        *,
        clock: Callable[[], float] = time.monotonic,
        mavutil_module: object | None = None,
    ) -> None:
        if not isinstance(connection_config, ConnectionConfig):
            raise TypeError("connection_config must be a ConnectionConfig")
        if not callable(clock):
            raise TypeError("clock must be callable")

        self._connection_config = connection_config
        self._clock = clock
        self._mavutil = mavutil_module
        self._connection: Any | None = None
        self._last_heartbeat_at: float | None = None
        self._transport_failed = False
        self._state = FlightState(ConnectionState.DISCONNECTED, timestamp=self._now())
        self._lifecycle_lock = RLock()
        self._state_lock = RLock()
        self._send_lock = Lock()
        self._receive_lock = Lock()

    @property
    def connection_config(self) -> ConnectionConfig:
        return self._connection_config

    @property
    def is_open(self) -> bool:
        with self._lifecycle_lock:
            return self._connection is not None

    def connect(self, timeout: float) -> None:
        timeout_value = _positive_float(timeout, "timeout")
        with self._lifecycle_lock:
            if self._connection is not None:
                raise BackendConnectionError("pymavlink backend is already open")
            self._transport_failed = False
            self._reset_state(ConnectionState.CONNECTING)
            try:
                mavutil = self._mavutil or _load_mavutil()
            except BackendConnectionError:
                self._mark_transport_error()
                raise
            self._mavutil = mavutil

            try:
                connection = mavutil.mavlink_connection(
                    self._connection_config.device,
                    baud=self._connection_config.baud,
                    autoreconnect=False,
                )
                _install_pymavlink_instance_cache_guard(connection)
            except Exception as exc:
                self._mark_transport_error()
                raise BackendConnectionError(
                    f"unable to open flight connection '{self._connection_config.device}'"
                ) from exc

            self._connection = connection
            try:
                self._wait_for_target_heartbeat(timeout_value)
                connection.target_system = self._connection_config.system_id
                connection.target_component = self._connection_config.component_id
            except Exception:
                self._close_after_failed_connect()
                raise

    def close(self) -> None:
        with self._lifecycle_lock:
            connection = self._connection
            if connection is None:
                self._reset_state(ConnectionState.DISCONNECTED)
                return
            try:
                connection.close()
            except Exception as exc:
                self._mark_transport_error()
                raise BackendConnectionError("unable to close pymavlink connection") from exc
            finally:
                self._connection = None
                self._last_heartbeat_at = None
            self._reset_state(ConnectionState.DISCONNECTED)
            self._transport_failed = False

    def get_state(self) -> FlightState:
        connection = self._connection
        if connection is not None:
            try:
                with self._receive_lock:
                    for _ in range(_MAX_DRAIN_MESSAGES):
                        message = connection.recv_match(blocking=False)
                        if message is None:
                            break
                        self._process_message(message)
            except Exception as exc:
                self._mark_transport_error()
                raise BackendConnectionError("failed while receiving MAVLink state") from exc

        self._refresh_connection_health()
        with self._state_lock:
            return self._state

    def send_arm(self, timeout: float) -> CommandResult:
        mavlink = self._mavlink_constants()
        return self._send_command_long(
            mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            timeout,
        )

    def send_disarm(self, timeout: float) -> CommandResult:
        mavlink = self._mavlink_constants()
        return self._send_command_long(
            mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            timeout,
        )

    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        if not isinstance(mode, str) or not mode.strip():
            raise BackendCommandError("mode must be a non-empty string")
        timeout_value = _positive_float(timeout, "timeout")
        connection = self._require_healthy_connection()
        requested_mode = mode.strip().upper()

        try:
            mode_mapping = connection.mode_mapping()
        except Exception as exc:
            raise BackendCommandError("unable to read PX4 mode mapping") from exc
        if not isinstance(mode_mapping, Mapping) or requested_mode not in mode_mapping:
            raise BackendCommandError(f"PX4 mode is not available: {requested_mode}")

        try:
            with self._send_lock:
                connection.set_mode(requested_mode)
                self._raise_if_serial_port_dead(
                    connection, f"failed to send mode request: {requested_mode}"
                )
        except Exception as exc:
            if isinstance(exc, BackendConnectionError):
                raise
            self._mark_transport_error()
            raise BackendConnectionError(f"failed to send mode request: {requested_mode}") from exc

        return self._wait_for_command_ack(
            self._mavlink_constants().MAV_CMD_DO_SET_MODE, timeout_value
        )

    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        if not isinstance(command, VelocityCommand):
            raise BackendCommandError("command must be a VelocityCommand")
        connection = self._require_healthy_connection()
        mavlink = self._mavlink_constants()
        time_boot_ms = int(self._now() * 1000.0) & 0xFFFFFFFF

        try:
            with self._send_lock:
                connection.mav.set_position_target_local_ned_send(
                    time_boot_ms,
                    self._connection_config.system_id,
                    self._connection_config.component_id,
                    mavlink.MAV_FRAME_BODY_NED,
                    _VELOCITY_TYPE_MASK,
                    0.0,
                    0.0,
                    0.0,
                    command.forward,
                    command.right,
                    -command.up,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    command.yaw_rate,
                )
                self._raise_if_serial_port_dead(
                    connection, "failed to send velocity setpoint"
                )
        except Exception as exc:
            if isinstance(exc, BackendConnectionError):
                raise
            self._mark_transport_error()
            raise BackendConnectionError("failed to send velocity setpoint") from exc

    def send_takeoff(self, relative_height_m: float, timeout: float) -> CommandResult:
        _positive_float(relative_height_m, "relative_height_m")
        _positive_float(timeout, "timeout")
        raise BackendCommandError(
            "real takeoff is disabled until relative-height command framing "
            "and altitude telemetry are flight-verified"
        )

    def send_land(self, timeout: float) -> CommandResult:
        mavlink = self._mavlink_constants()
        return self._send_command_long(
            mavlink.MAV_CMD_NAV_LAND,
            (0.0, 0.0, 0.0, 0.0, math.nan, math.nan, 0.0),
            timeout,
        )

    def _send_command_long(
        self,
        command_id: int,
        parameters: tuple[float, float, float, float, float, float, float],
        timeout: float,
    ) -> CommandResult:
        timeout_value = _positive_float(timeout, "timeout")
        connection = self._require_healthy_connection()
        try:
            with self._send_lock:
                connection.mav.command_long_send(
                    self._connection_config.system_id,
                    self._connection_config.component_id,
                    command_id,
                    0,
                    *parameters,
                )
                self._raise_if_serial_port_dead(
                    connection, f"failed to send MAVLink command {command_id}"
                )
        except Exception as exc:
            if isinstance(exc, BackendConnectionError):
                raise
            self._mark_transport_error()
            raise BackendConnectionError(f"failed to send MAVLink command {command_id}") from exc
        return self._wait_for_command_ack(command_id, timeout_value)

    def _wait_for_target_heartbeat(self, timeout: float) -> None:
        connection = self._require_open_connection()
        deadline = self._now() + timeout
        with self._receive_lock:
            while True:
                remaining = deadline - self._now()
                if remaining <= 0.0:
                    raise BackendTimeoutError("timed out waiting for target heartbeat")
                try:
                    message = connection.recv_match(blocking=True, timeout=remaining)
                except Exception as exc:
                    self._mark_transport_error()
                    raise BackendConnectionError("failed while waiting for target heartbeat") from exc
                if message is None:
                    raise BackendTimeoutError("timed out waiting for target heartbeat")
                if not self._is_target_message(message):
                    continue
                self._process_message(message)
                if message.get_type() == "HEARTBEAT":
                    return

    def _wait_for_command_ack(self, command_id: int, timeout: float) -> CommandResult:
        connection = self._require_open_connection()
        deadline = self._now() + timeout
        with self._receive_lock:
            while True:
                remaining = deadline - self._now()
                if remaining <= 0.0:
                    raise BackendTimeoutError(
                        f"timed out waiting for COMMAND_ACK for command {command_id}"
                    )
                try:
                    message = connection.recv_match(blocking=True, timeout=remaining)
                except Exception as exc:
                    self._mark_transport_error()
                    raise BackendConnectionError("failed while waiting for COMMAND_ACK") from exc
                if message is None:
                    raise BackendTimeoutError(
                        f"timed out waiting for COMMAND_ACK for command {command_id}"
                    )
                if not self._is_target_message(message):
                    continue
                if message.get_type() == "COMMAND_ACK" and message.command == command_id:
                    return self._decode_command_ack(message)
                self._process_message(message)

    def _decode_command_ack(self, message: object) -> CommandResult:
        mavlink = self._mavlink_constants()
        status_by_result = {
            mavlink.MAV_RESULT_ACCEPTED: CommandStatus.ACCEPTED,
            mavlink.MAV_RESULT_IN_PROGRESS: CommandStatus.IN_PROGRESS,
            mavlink.MAV_RESULT_TEMPORARILY_REJECTED: CommandStatus.TEMPORARILY_REJECTED,
            mavlink.MAV_RESULT_DENIED: CommandStatus.DENIED,
            mavlink.MAV_RESULT_UNSUPPORTED: CommandStatus.UNSUPPORTED,
            mavlink.MAV_RESULT_FAILED: CommandStatus.FAILED,
        }
        cancelled_result = getattr(mavlink, "MAV_RESULT_CANCELLED", None)
        if cancelled_result is not None:
            status_by_result[int(cancelled_result)] = CommandStatus.CANCELLED
        raw_result = int(getattr(message, "result"))
        status = status_by_result.get(raw_result, CommandStatus.FAILED)
        if status in (CommandStatus.ACCEPTED, CommandStatus.IN_PROGRESS):
            return CommandResult(status)
        result_param2 = getattr(message, "result_param2", None)
        detail = f"MAVLink result={raw_result}"
        if result_param2 not in (None, 0):
            detail += f", result_param2={result_param2}"
        return CommandResult(status, detail)

    def _process_message(self, message: object) -> None:
        if not self._is_target_message(message):
            return
        message_type = message.get_type()
        now = self._now()
        updates: dict[str, object] = {"timestamp": now}

        if message_type == "HEARTBEAT":
            mavlink = self._mavlink_constants()
            custom_mode = int(getattr(message, "custom_mode"))
            main_mode = (custom_mode >> 16) & 0xFF
            updates.update(
                connection_state=(
                    ConnectionState.ERROR
                    if self._transport_failed
                    else ConnectionState.CONNECTED
                ),
                armed=bool(int(getattr(message, "base_mode")) & mavlink.MAV_MODE_FLAG_SAFETY_ARMED),
                mode=self._decode_px4_mode(custom_mode),
                offboard_active=main_mode == _PX4_OFFBOARD_MAIN_MODE,
            )
            self._last_heartbeat_at = now
        elif message_type == "ATTITUDE":
            updates.update(
                roll_deg=math.degrees(float(getattr(message, "roll"))),
                pitch_deg=math.degrees(float(getattr(message, "pitch"))),
                yaw_deg=math.degrees(float(getattr(message, "yaw"))),
            )
        elif message_type == "SYS_STATUS":
            voltage_mv = int(getattr(message, "voltage_battery"))
            current_ca = int(getattr(message, "current_battery"))
            remaining = int(getattr(message, "battery_remaining"))
            updates.update(
                battery_voltage=None
                if voltage_mv in (0, 65535)
                else voltage_mv / 1000.0,
                battery_current_a=None if current_ca < 0 else current_ca / 100.0,
                battery_remaining=None if remaining < 0 else float(remaining),
                battery_timestamp=now,
            )
        elif message_type == "GPS_RAW_INT":
            satellites = int(getattr(message, "satellites_visible"))
            updates.update(
                gps_fix_type=int(getattr(message, "fix_type")),
                satellites_visible=None if satellites == 255 else satellites,
            )
        elif message_type == "LOCAL_POSITION_NED":
            local_down_m = _finite_or_none(getattr(message, "z"))
            updates.update(
                local_position_north_m=_finite_or_none(getattr(message, "x")),
                local_position_east_m=_finite_or_none(getattr(message, "y")),
                relative_altitude_m=(
                    -local_down_m if local_down_m is not None else None
                ),
                local_velocity_north_m_s=_finite_or_none(getattr(message, "vx")),
                local_velocity_east_m_s=_finite_or_none(getattr(message, "vy")),
                local_velocity_down_m_s=_finite_or_none(getattr(message, "vz")),
            )
        elif message_type == "ESTIMATOR_STATUS":
            mavlink = self._mavlink_constants()
            flags = int(getattr(message, "flags"))
            horizontal_position = getattr(mavlink, "ESTIMATOR_POS_HORIZ_REL", 8) | getattr(
                mavlink, "ESTIMATOR_POS_HORIZ_ABS", 16
            )
            horizontal_velocity = getattr(mavlink, "ESTIMATOR_VELOCITY_HORIZ", 2)
            vertical_velocity = getattr(mavlink, "ESTIMATOR_VELOCITY_VERT", 4)
            vertical_position = getattr(mavlink, "ESTIMATOR_POS_VERT_ABS", 32) | getattr(
                mavlink, "ESTIMATOR_POS_VERT_AGL", 64
            )
            updates.update(
                estimator_timestamp=now,
                position_valid=bool(flags & horizontal_position),
                velocity_valid=bool(flags & horizontal_velocity and flags & vertical_velocity),
                horizontal_velocity_valid=bool(flags & horizontal_velocity),
                vertical_velocity_valid=bool(flags & vertical_velocity),
                vertical_position_valid=bool(flags & vertical_position),
            )
        elif message_type == "EXTENDED_SYS_STATE":
            mavlink = self._mavlink_constants()
            landed_state = int(getattr(message, "landed_state"))
            if landed_state == mavlink.MAV_LANDED_STATE_ON_GROUND:
                updates["landed"] = True
            elif landed_state in (
                mavlink.MAV_LANDED_STATE_IN_AIR,
                mavlink.MAV_LANDED_STATE_TAKEOFF,
                mavlink.MAV_LANDED_STATE_LANDING,
            ):
                updates["landed"] = False
            else:
                updates["landed"] = None
        else:
            return

        with self._state_lock:
            self._state = replace(self._state, **updates)

    def _decode_px4_mode(self, custom_mode: int) -> str:
        main_mode = (custom_mode >> 16) & 0xFF
        sub_mode = (custom_mode >> 24) & 0xFF
        mode_map = getattr(self._mavutil, "px4_map", {})
        if isinstance(mode_map, Mapping):
            for name, values in mode_map.items():
                if (
                    isinstance(name, str)
                    and isinstance(values, (tuple, list))
                    and len(values) >= 3
                    and int(values[1]) == main_mode
                    and int(values[2]) == sub_mode
                ):
                    return name
        if main_mode == _PX4_OFFBOARD_MAIN_MODE:
            return "OFFBOARD"
        return f"PX4_MAIN_{main_mode}_SUB_{sub_mode}"

    def _is_target_message(self, message: object) -> bool:
        try:
            return (
                message.get_srcSystem() == self._connection_config.system_id
                and message.get_srcComponent() == self._connection_config.component_id
            )
        except (AttributeError, TypeError, ValueError):
            return False

    def _require_healthy_connection(self) -> Any:
        connection = self._require_open_connection()
        self._raise_if_serial_port_dead(
            connection, "pymavlink serial transport is marked dead"
        )
        self._refresh_connection_health()
        with self._state_lock:
            if not self._state.connected:
                raise BackendConnectionError("target heartbeat is not healthy")
        return connection

    def _raise_if_serial_port_dead(self, connection: Any, message: str) -> None:
        """Convert pymavlink mavserial's swallowed write error into backend failure."""

        if getattr(connection, "portdead", False) is True:
            self._mark_transport_error()
            raise BackendConnectionError(message)

    def _require_open_connection(self) -> Any:
        connection = self._connection
        if connection is None:
            raise BackendConnectionError("pymavlink backend is not open")
        return connection

    def _refresh_connection_health(self) -> None:
        with self._state_lock:
            if self._connection is None:
                return
            if self._transport_failed:
                if self._state.connection_state is not ConnectionState.ERROR:
                    self._state = replace(
                        self._state,
                        connection_state=ConnectionState.ERROR,
                        timestamp=self._now(),
                    )
                return
            if self._last_heartbeat_at is None:
                return
            if (
                self._state.connection_state is ConnectionState.CONNECTED
                and self._now() - self._last_heartbeat_at
                > self._connection_config.heartbeat_timeout_s
            ):
                self._state = replace(
                    self._state,
                    connection_state=ConnectionState.STALE,
                    timestamp=self._now(),
                )

    def _set_connection_state(self, connection_state: ConnectionState) -> None:
        with self._state_lock:
            self._state = replace(
                self._state,
                connection_state=connection_state,
                timestamp=self._now(),
            )

    def _reset_state(self, connection_state: ConnectionState) -> None:
        with self._state_lock:
            self._state = FlightState(connection_state, timestamp=self._now())

    def _mark_transport_error(self) -> None:
        self._transport_failed = True
        self._set_connection_state(ConnectionState.ERROR)

    def _close_after_failed_connect(self) -> None:
        connection = self._connection
        self._connection = None
        self._last_heartbeat_at = None
        self._transport_failed = True
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
        self._set_connection_state(ConnectionState.ERROR)

    def _mavlink_constants(self) -> Any:
        mavutil = self._mavutil
        if mavutil is None or not hasattr(mavutil, "mavlink"):
            raise BackendConnectionError("pymavlink is not loaded")
        return mavutil.mavlink

    def _now(self) -> float:
        value = self._clock()
        if isinstance(value, bool) or not isinstance(value, Real):
            raise TypeError("clock must return a real number")
        converted = float(value)
        if not math.isfinite(converted) or converted < 0.0:
            raise ValueError("clock must return a finite non-negative value")
        return converted


def _load_mavutil() -> object:
    try:
        return importlib.import_module("pymavlink.mavutil")
    except ImportError as exc:
        raise BackendConnectionError(
            "pymavlink is required only for the real flight backend; install the flight extra"
        ) from exc


def _install_pymavlink_instance_cache_guard(connection: object) -> None:
    """Prepare pymavlink's missing cache for a later instance-valued message."""

    original_post_message = getattr(connection, "post_message", None)
    if not callable(original_post_message):
        return

    def guarded_post_message(message: object) -> None:
        instance_field = getattr(message, "_instance_field", None)
        if instance_field is not None and getattr(message, instance_field, None) is not None:
            try:
                source_system = message.get_srcSystem()
                message_type = message.get_type()
                system_state = connection.sysid_state.get(source_system)
                if system_state is not None:
                    cached_message = system_state.messages.get(message_type)
                    if (
                        cached_message is not None
                        and getattr(cached_message, "_instances", None) is None
                    ):
                        cached_message._instances = {}
            except (AttributeError, TypeError, ValueError):
                # The original pymavlink handler remains responsible for
                # validation and for surfacing unrelated parsing errors.
                pass
        original_post_message(message)

    connection.post_message = guarded_post_message


def _positive_float(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise BackendCommandError(f"{field} must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise BackendCommandError(f"{field} must be finite and greater than zero")
    return converted


def _finite_or_none(value: object) -> float | None:
    converted = float(value)
    return converted if math.isfinite(converted) else None
