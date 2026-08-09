"""Deterministic, hardware-free backend for FlightController tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import math
from numbers import Real
from threading import RLock
import time

from .backend import (
    BackendCall,
    BackendCommandError,
    BackendConnectionError,
    BackendError,
    BackendOperation,
    CommandResult,
    CommandStatus,
)
from .config import ConnectionConfig
from .types import ConnectionState, FlightState, VelocityCommand


_COMMAND_OPERATIONS = frozenset(
    {
        BackendOperation.ARM,
        BackendOperation.DISARM,
        BackendOperation.SET_MODE,
        BackendOperation.TAKEOFF,
        BackendOperation.LAND,
    }
)


class FakeFlightBackend:
    """Thread-safe backend with injectable state, ACKs, and failures.

    Accepted command results deliberately do not mutate ``FlightState``. Tests
    must inject the subsequent state transition, preserving the project rule
    that an accepted ACK is not proof that the transition completed.
    """

    def __init__(
        self,
        connection_config: ConnectionConfig,
        *,
        clock: Callable[[], float] = time.monotonic,
        initial_state: FlightState | None = None,
    ) -> None:
        if not isinstance(connection_config, ConnectionConfig):
            raise TypeError("connection_config must be a ConnectionConfig")
        if not callable(clock):
            raise TypeError("clock must be callable")

        self._connection_config = connection_config
        self._clock = clock
        self._lock = RLock()
        self._open = False
        self._state = initial_state or FlightState(
            ConnectionState.DISCONNECTED, timestamp=self._now()
        )
        self._calls: list[BackendCall] = []
        self._results = {
            operation: CommandResult(CommandStatus.ACCEPTED)
            for operation in _COMMAND_OPERATIONS
        }
        self._failures: dict[BackendOperation, BackendError] = {}

    @property
    def connection_config(self) -> ConnectionConfig:
        return self._connection_config

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open

    @property
    def calls(self) -> tuple[BackendCall, ...]:
        """Return an immutable snapshot of recorded calls."""

        with self._lock:
            return tuple(self._calls)

    def clear_calls(self) -> None:
        with self._lock:
            self._calls.clear()

    def set_command_result(
        self, operation: BackendOperation, result: CommandResult
    ) -> None:
        """Configure a normalized ACK for one command operation."""

        if operation not in _COMMAND_OPERATIONS:
            raise ValueError(f"{operation!r} is not a command operation")
        if not isinstance(result, CommandResult):
            raise TypeError("result must be a CommandResult")
        with self._lock:
            self._results[operation] = result

    def set_failure(
        self, operation: BackendOperation, error: BackendError | None
    ) -> None:
        """Inject or clear a persistent backend failure for an operation."""

        if not isinstance(operation, BackendOperation):
            raise TypeError("operation must be a BackendOperation")
        if error is not None and not isinstance(error, BackendError):
            raise TypeError("error must be a BackendError or None")
        with self._lock:
            if error is None:
                self._failures.pop(operation, None)
            else:
                self._failures[operation] = error

    def inject_state(self, state: FlightState) -> None:
        """Replace the normalized state returned to the controller."""

        if not isinstance(state, FlightState):
            raise TypeError("state must be a FlightState")
        with self._lock:
            self._state = state

    def inject_heartbeat(
        self,
        *,
        system_id: int,
        component_id: int,
        armed: bool,
        mode: str | None,
        offboard_active: bool,
    ) -> bool:
        """Apply a fake heartbeat only when it matches the configured target."""

        _target_id(system_id, "system_id")
        _target_id(component_id, "component_id")
        with self._lock:
            if not self._open:
                return False
            if (
                system_id != self._connection_config.system_id
                or component_id != self._connection_config.component_id
            ):
                return False
            self._state = replace(
                self._state,
                connection_state=ConnectionState.CONNECTED,
                timestamp=self._now(),
                armed=armed,
                mode=mode,
                offboard_active=offboard_active,
            )
            return True

    def connect(self, timeout: float) -> None:
        timeout_value = _positive_float(timeout, "timeout")
        with self._lock:
            self._record(BackendOperation.CONNECT, timeout_value)
            self._raise_configured_failure(BackendOperation.CONNECT)
            self._open = True
            self._state = replace(
                self._state,
                connection_state=ConnectionState.CONNECTED,
                timestamp=self._now(),
            )

    def close(self) -> None:
        with self._lock:
            self._record(BackendOperation.CLOSE)
            self._raise_configured_failure(BackendOperation.CLOSE)
            self._open = False
            self._state = replace(
                self._state,
                connection_state=ConnectionState.DISCONNECTED,
                timestamp=self._now(),
            )

    def get_state(self) -> FlightState:
        with self._lock:
            return self._state

    def send_arm(self, timeout: float) -> CommandResult:
        return self._command(BackendOperation.ARM, _positive_float(timeout, "timeout"))

    def send_disarm(self, timeout: float) -> CommandResult:
        return self._command(BackendOperation.DISARM, _positive_float(timeout, "timeout"))

    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        if not isinstance(mode, str) or not mode.strip():
            raise BackendCommandError("mode must be a non-empty string")
        payload = (mode.strip(), _positive_float(timeout, "timeout"))
        return self._command(BackendOperation.SET_MODE, payload)

    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        if not isinstance(command, VelocityCommand):
            raise BackendCommandError("command must be a VelocityCommand")
        with self._lock:
            self._record(BackendOperation.VELOCITY, command)
            self._raise_configured_failure(BackendOperation.VELOCITY)
            self._require_connected()

    def send_takeoff(self, relative_height_m: float, timeout: float) -> CommandResult:
        height = _positive_float(relative_height_m, "relative_height_m")
        payload = (height, _positive_float(timeout, "timeout"))
        return self._command(BackendOperation.TAKEOFF, payload)

    def send_land(self, timeout: float) -> CommandResult:
        return self._command(BackendOperation.LAND, _positive_float(timeout, "timeout"))

    def _command(self, operation: BackendOperation, payload: object) -> CommandResult:
        with self._lock:
            self._record(operation, payload)
            self._raise_configured_failure(operation)
            self._require_connected()
            return self._results[operation]

    def _record(self, operation: BackendOperation, payload: object | None = None) -> None:
        self._calls.append(BackendCall(operation, self._now(), payload))

    def _raise_configured_failure(self, operation: BackendOperation) -> None:
        error = self._failures.get(operation)
        if error is not None:
            raise error

    def _require_connected(self) -> None:
        if not self._open:
            raise BackendConnectionError("fake backend resources are not open")
        if not self._state.connected:
            raise BackendConnectionError("fake backend target heartbeat is not healthy")

    def _now(self) -> float:
        value = self._clock()
        if isinstance(value, bool) or not isinstance(value, Real):
            raise TypeError("clock must return a real number")
        converted = float(value)
        if not math.isfinite(converted) or converted < 0.0:
            raise ValueError("clock must return a finite non-negative value")
        return converted


def _positive_float(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise BackendCommandError(f"{field} must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise BackendCommandError(f"{field} must be finite and greater than zero")
    return converted


def _target_id(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    if not 1 <= value <= 255:
        raise ValueError(f"{field} must be between 1 and 255")
    return value
