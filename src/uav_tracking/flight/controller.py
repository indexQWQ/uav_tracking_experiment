"""Public FlightController connection and state lifecycle."""

from __future__ import annotations

from collections.abc import Callable
import math
from numbers import Real
from threading import RLock
import time

from .backend import (
    BackendError,
    BackendTimeoutError,
    FlightBackend,
)
from .config import FlightConfig, VelocityLimits
from .errors import (
    CommandRejectedError,
    CommandTimeoutError,
    ConnectionTimeoutError,
    FlightControlError,
    InvalidCommandError,
    InvalidFlightStateError,
    OffboardExitError,
    OffboardStartError,
)
from .mavlink_backend import PymavlinkBackend
from .offboard_sender import OffboardSender, OffboardSenderError
from .types import FlightState, VelocityCommand


_STATE_POLL_INTERVAL_S = 0.05
_POSITION_HOLD_EXIT_MODES = frozenset({"POSITION", "POSCTL"})


class FlightController:
    """Safe public boundary between high-level callers and a flight backend.

    Construction has no I/O side effects. The current F1-12 surface covers
    connection, state, normal ARM/DISARM, Offboard lifecycle, and safe release.
    """

    def __init__(
        self,
        config: FlightConfig,
        *,
        backend: FlightBackend | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(config, FlightConfig):
            raise TypeError("config must be a FlightConfig")
        selected_backend = backend if backend is not None else PymavlinkBackend(config.connection)
        if not isinstance(selected_backend, FlightBackend):
            raise TypeError("backend must implement FlightBackend")
        if selected_backend.connection_config != config.connection:
            raise ValueError("backend connection_config must match FlightConfig.connection")
        if not callable(clock):
            raise TypeError("clock must be callable")
        if not callable(sleeper):
            raise TypeError("sleeper must be callable")

        self._config = config
        self._backend = selected_backend
        self._clock = clock
        self._sleeper = sleeper
        self._lock = RLock()
        self._sender = OffboardSender(
            selected_backend,
            config.offboard.send_rate_hz,
            config.offboard.command_timeout_s,
            clock=clock,
        )

    @property
    def config(self) -> FlightConfig:
        """Return the immutable validated configuration."""

        return self._config

    def connect(self, timeout: float = 10.0) -> None:
        """Establish a healthy target connection without ARM or Offboard actions."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            if self._backend.is_open:
                raise InvalidFlightStateError("FlightController is already connected or opening")
            try:
                self._backend.connect(timeout_value)
                state = self._backend.get_state()
            except BackendTimeoutError as exc:
                cleanup_error = self._cleanup_failed_connect()
                if cleanup_error is not None:
                    raise FlightControlError(
                        "connection timed out and backend cleanup also failed"
                    ) from cleanup_error
                raise ConnectionTimeoutError("timed out connecting to target flight controller") from exc
            except BackendError as exc:
                cleanup_error = self._cleanup_failed_connect()
                if cleanup_error is not None:
                    raise FlightControlError(
                        "connection failed and backend cleanup also failed"
                    ) from cleanup_error
                raise FlightControlError("unable to connect to target flight controller") from exc

            if not state.connected:
                cleanup_error = self._cleanup_failed_connect()
                if cleanup_error is not None:
                    raise FlightControlError(
                        "backend returned unhealthy state and cleanup failed"
                    ) from cleanup_error
                raise ConnectionTimeoutError(
                    "backend opened but target heartbeat is not healthy"
                )

    def is_connected(self) -> bool:
        """Return target heartbeat health, not merely whether resources are open."""

        with self._lock:
            if not self._backend.is_open:
                return False
            return self.get_state().connected

    def get_state(self) -> FlightState:
        """Return the latest normalized state or expose a clear control error."""

        with self._lock:
            try:
                return self._backend.get_state()
            except BackendError as exc:
                raise FlightControlError("unable to read flight-controller state") from exc

    def arm(self, timeout: float = 8.0) -> None:
        """Request normal ARM and confirm the heartbeat armed flag."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            state = self.get_state()
            _require_connected(state, "arm")
            if state.armed:
                return
            if state.landed is False:
                raise InvalidFlightStateError("refusing to arm while state is airborne")
            self._execute_armed_transition(
                desired_armed=True,
                timeout=timeout_value,
                operation="arm",
            )

    def disarm(self, timeout: float = 8.0) -> None:
        """Request normal DISARM only from a confirmed landed state."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            state = self.get_state()
            _require_connected(state, "disarm")
            if not state.armed:
                return
            if state.landed is not True:
                raise InvalidFlightStateError(
                    "refusing to disarm without confirmed landed=True"
                )
            self._execute_armed_transition(
                desired_armed=False,
                timeout=timeout_value,
                operation="disarm",
            )

    def start_offboard(self, timeout: float = 5.0) -> None:
        """Start a zero-setpoint stream, request Offboard, and confirm mode state."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            if timeout_value <= self._config.offboard.prestream_s:
                raise InvalidCommandError(
                    "start_offboard timeout must exceed configured prestream_s"
                )
            state = self.get_state()
            _require_connected(state, "start Offboard")
            if state.offboard_active:
                self._require_sender_healthy(OffboardStartError, "Offboard sender")
                return

            self._stop_sender()
            deadline = self._now() + timeout_value
            self._start_zero_sender()
            try:
                self._sleeper(self._config.offboard.prestream_s)
                self._require_sender_healthy(
                    OffboardStartError, "Offboard sender failed during pre-stream"
                )
                remaining = _remaining_time(deadline, self._now(), "start Offboard")
                result = self._backend.request_mode("OFFBOARD", remaining)
            except CommandTimeoutError as exc:
                self._stop_sender_after_failed_entry()
                raise OffboardStartError("Offboard pre-stream exceeded start timeout") from exc
            except BackendTimeoutError as exc:
                raise OffboardStartError("OFFBOARD mode COMMAND_ACK timed out") from exc
            except BackendError as exc:
                self._stop_sender_after_failed_entry()
                raise OffboardStartError("unable to request OFFBOARD mode") from exc
            except OffboardStartError:
                self._stop_sender_after_failed_entry()
                raise

            if not result.acknowledged:
                self._stop_sender_after_failed_entry()
                detail = f": {result.detail}" if result.detail else ""
                raise OffboardStartError(
                    f"OFFBOARD mode rejected with status={result.status.value}{detail}"
                )

            while True:
                self._require_sender_healthy(
                    OffboardStartError, "Offboard sender failed while confirming mode"
                )
                state = self.get_state()
                if not state.connected:
                    raise OffboardStartError(
                        "connection became unhealthy while confirming OFFBOARD mode"
                    )
                if state.offboard_active:
                    return
                try:
                    remaining = _remaining_time(
                        deadline, self._now(), "start Offboard"
                    )
                except CommandTimeoutError as exc:
                    raise OffboardStartError(
                        "OFFBOARD mode state confirmation timed out"
                    ) from exc
                self._sleeper(min(_STATE_POLL_INTERVAL_S, remaining))

    def stop_offboard(self, timeout: float = 5.0) -> None:
        """Exit Offboard through the configured mode before stopping its sender."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            state = self.get_state()
            _require_connected(state, "stop Offboard")
            if not state.offboard_active:
                self._stop_sender()
                return

            self._require_sender_healthy(OffboardExitError, "Offboard sender")
            exit_mode = self._config.offboard.exit_mode
            if exit_mode is None:
                raise OffboardExitError(
                    "cannot stop Offboard: offboard.exit_mode is not configured"
                )
            _validate_offboard_exit_estimator(
                state,
                exit_mode,
                now=self._now(),
                max_status_age_s=self._config.estimator.max_status_age_s,
            )

            deadline = self._now() + timeout_value
            try:
                remaining = _remaining_time(deadline, self._now(), "stop Offboard")
                result = self._backend.request_mode(exit_mode, remaining)
            except CommandTimeoutError as exc:
                raise OffboardExitError("Offboard exit exceeded timeout") from exc
            except BackendTimeoutError as exc:
                raise OffboardExitError(
                    f"{exit_mode} mode COMMAND_ACK timed out during Offboard exit"
                ) from exc
            except BackendError as exc:
                raise OffboardExitError(
                    f"unable to request configured Offboard exit mode {exit_mode}"
                ) from exc

            if not result.acknowledged:
                detail = f": {result.detail}" if result.detail else ""
                raise OffboardExitError(
                    f"Offboard exit mode rejected with status={result.status.value}{detail}"
                )

            while True:
                self._require_sender_healthy(
                    OffboardExitError, "Offboard sender failed while confirming exit"
                )
                state = self.get_state()
                if not state.connected:
                    raise OffboardExitError(
                        "connection became unhealthy while confirming Offboard exit"
                    )
                if not state.offboard_active and _mode_matches(state.mode, exit_mode):
                    self._stop_sender()
                    return
                try:
                    remaining = _remaining_time(
                        deadline, self._now(), "stop Offboard"
                    )
                except CommandTimeoutError as exc:
                    raise OffboardExitError(
                        "Offboard exit state confirmation timed out"
                    ) from exc
                self._sleeper(min(_STATE_POLL_INTERVAL_S, remaining))

    def set_velocity(
        self,
        forward: float,
        right: float,
        up: float,
        yaw_rate: float = 0.0,
    ) -> None:
        """Atomically update the body-relative desired velocity command."""

        try:
            command = VelocityCommand(forward, right, up, yaw_rate)
        except (TypeError, ValueError) as exc:
            raise InvalidCommandError(
                "velocity components must be finite real numbers"
            ) from exc

        with self._lock:
            state = self.get_state()
            _require_connected(state, "set velocity")
            if not state.offboard_active:
                raise InvalidFlightStateError(
                    "cannot set velocity while Offboard is not active"
                )
            _validate_velocity_command(command, self._config.limits)
            _validate_estimator_for_velocity(
                state,
                command,
                now=self._now(),
                max_status_age_s=self._config.estimator.max_status_age_s,
            )
            self._require_sender_healthy(FlightControlError, "Offboard sender failed")
            try:
                self._sender.update(command)
            except OffboardSenderError as exc:
                raise FlightControlError(
                    "unable to update desired velocity command"
                ) from exc

    def stop(self) -> None:
        """Send and confirm a zero motion intent while keeping Offboard active."""

        with self._lock:
            state = self.get_state()
            _require_connected(state, "stop")
            if not state.offboard_active:
                raise InvalidFlightStateError(
                    "cannot stop motion while Offboard is not active"
                )
            self._require_sender_healthy(FlightControlError, "Offboard sender failed")
            try:
                revision = self._sender.update(VelocityCommand.zero())
                self._sender.wait_until_sent(
                    revision, self._config.offboard.command_timeout_s
                )
            except OffboardSenderError as exc:
                raise FlightControlError(
                    "zero velocity command was not confirmed as sent"
                ) from exc

    def takeoff(self, height: float, timeout: float) -> None:
        """Request normal takeoff and confirm the relative target height."""

        height_value = _positive_measurement(height, "height")
        timeout_value = _positive_timeout(timeout)
        with self._lock:
            state = self.get_state()
            _require_connected(state, "take off")
            if state.offboard_active:
                raise InvalidFlightStateError(
                    "cannot request normal takeoff while Offboard is active"
                )
            if not state.armed:
                raise InvalidFlightStateError(
                    "cannot take off before normal ARM is confirmed"
                )
            if state.landed is not True:
                raise InvalidFlightStateError(
                    "takeoff requires confirmed landed=True"
                )
            if state.relative_altitude_m is None:
                raise InvalidFlightStateError(
                    "takeoff requires verified relative-altitude telemetry"
                )
            if not state.vertical_position_valid:
                raise InvalidFlightStateError(
                    "takeoff requires a valid vertical-position estimate"
                )

            baseline_altitude = state.relative_altitude_m
            deadline = self._now() + timeout_value
            try:
                remaining = _remaining_time(deadline, self._now(), "takeoff")
                result = self._backend.send_takeoff(height_value, remaining)
            except BackendTimeoutError as exc:
                raise CommandTimeoutError("takeoff COMMAND_ACK timed out") from exc
            except BackendError as exc:
                raise FlightControlError("unable to send takeoff command") from exc

            if not result.acknowledged:
                detail = f": {result.detail}" if result.detail else ""
                raise CommandRejectedError(
                    f"takeoff rejected with status={result.status.value}{detail}"
                )

            while True:
                state = self.get_state()
                if not state.connected:
                    raise FlightControlError(
                        "connection became unhealthy while confirming takeoff"
                    )
                if (
                    state.landed is False
                    and state.relative_altitude_m is not None
                    and state.relative_altitude_m - baseline_altitude >= height_value
                ):
                    return
                remaining = _remaining_time(
                    deadline, self._now(), "takeoff target"
                )
                self._sleeper(min(_STATE_POLL_INTERVAL_S, remaining))

    def land(self, timeout: float) -> None:
        """Request normal controlled landing and confirm landed state."""

        timeout_value = _positive_timeout(timeout)
        with self._lock:
            state = self.get_state()
            _require_connected(state, "land")
            if state.landed is True:
                return
            if state.landed is not False:
                raise InvalidFlightStateError(
                    "land requires a known airborne landed=False state"
                )
            if not state.armed:
                raise InvalidFlightStateError(
                    "cannot request landing while already disarmed in air"
                )

            deadline = self._now() + timeout_value
            if state.offboard_active:
                self.stop()
            try:
                remaining = _remaining_time(deadline, self._now(), "land")
                result = self._backend.send_land(remaining)
            except BackendTimeoutError as exc:
                raise CommandTimeoutError("land COMMAND_ACK timed out") from exc
            except BackendError as exc:
                raise FlightControlError("unable to send land command") from exc

            if not result.acknowledged:
                detail = f": {result.detail}" if result.detail else ""
                raise CommandRejectedError(
                    f"land rejected with status={result.status.value}{detail}"
                )

            while True:
                state = self.get_state()
                if not state.connected:
                    raise FlightControlError(
                        "connection became unhealthy while confirming land"
                    )
                if not state.offboard_active:
                    self._stop_sender()
                if state.landed is True:
                    return
                remaining = _remaining_time(deadline, self._now(), "land")
                self._sleeper(min(_STATE_POLL_INTERVAL_S, remaining))

    def close(self) -> None:
        """Release safe backend resources without LAND, DISARM, or Kill actions."""

        with self._lock:
            if not self._backend.is_open:
                self._stop_sender()
                return
            state = self.get_state()
            unsafe_reasons = _unsafe_close_reasons(state)
            if unsafe_reasons:
                reasons = ", ".join(unsafe_reasons)
                raise InvalidFlightStateError(
                    f"refusing to close while flight state is unsafe: {reasons}"
                )
            self._stop_sender()
            try:
                self._backend.close()
            except BackendError as exc:
                raise FlightControlError("unable to close flight backend") from exc

    def _cleanup_failed_connect(self) -> BackendError | None:
        if not self._backend.is_open:
            return None
        try:
            self._backend.close()
        except BackendError as exc:
            return exc
        return None

    def _execute_armed_transition(
        self,
        *,
        desired_armed: bool,
        timeout: float,
        operation: str,
    ) -> None:
        deadline = self._now() + timeout
        try:
            remaining = _remaining_time(deadline, self._now(), operation)
            result = (
                self._backend.send_arm(remaining)
                if desired_armed
                else self._backend.send_disarm(remaining)
            )
        except BackendTimeoutError as exc:
            raise CommandTimeoutError(f"{operation} COMMAND_ACK timed out") from exc
        except BackendError as exc:
            raise FlightControlError(f"unable to send {operation} command") from exc

        if not result.acknowledged:
            detail = f": {result.detail}" if result.detail else ""
            raise CommandRejectedError(
                f"{operation} command rejected with status={result.status.value}{detail}"
            )

        while True:
            state = self.get_state()
            if not state.connected:
                raise FlightControlError(
                    f"connection became unhealthy while confirming {operation}"
                )
            if state.armed is desired_armed:
                return
            remaining = _remaining_time(deadline, self._now(), operation)
            self._sleeper(min(_STATE_POLL_INTERVAL_S, remaining))

    def _start_zero_sender(self) -> None:
        try:
            self._sender.start(VelocityCommand.zero())
        except OffboardSenderError as exc:
            raise OffboardStartError(
                "unable to send initial zero Offboard setpoint"
            ) from exc

    def _require_sender_healthy(
        self, error_type: type[FlightControlError], context: str
    ) -> None:
        try:
            self._sender.require_healthy()
        except OffboardSenderError as exc:
            raise error_type(context) from exc

    def _stop_sender_after_failed_entry(self) -> None:
        try:
            self._stop_sender()
        except FlightControlError:
            pass

    def _stop_sender(self) -> None:
        try:
            self._sender.stop()
        except OffboardSenderError as exc:
            raise FlightControlError("Offboard sender did not stop") from exc

    def _now(self) -> float:
        value = self._clock()
        if isinstance(value, bool) or not isinstance(value, Real):
            raise FlightControlError("controller clock must return a real number")
        converted = float(value)
        if not math.isfinite(converted) or converted < 0.0:
            raise FlightControlError(
                "controller clock must return a finite non-negative value"
            )
        return converted


def _unsafe_close_reasons(state: FlightState) -> tuple[str, ...]:
    reasons: list[str] = []
    if state.armed:
        reasons.append("ARMED")
    if state.offboard_active:
        reasons.append("Offboard active")
    if state.landed is False:
        reasons.append("airborne")
    return tuple(reasons)


def _require_connected(state: FlightState, operation: str) -> None:
    if not state.connected:
        raise InvalidFlightStateError(f"cannot {operation}: flight controller is not connected")


def _remaining_time(deadline: float, now: float, operation: str) -> float:
    remaining = deadline - now
    if remaining <= 0.0:
        raise CommandTimeoutError(f"{operation} state confirmation timed out")
    return remaining


def _mode_matches(actual: str | None, expected: str) -> bool:
    return actual is not None and actual.strip().upper() == expected.strip().upper()


def _validate_velocity_command(
    command: VelocityCommand, limits: VelocityLimits
) -> None:
    if command.is_zero:
        return
    if not limits.is_complete:
        raise InvalidCommandError(
            "non-zero velocity is disabled until all application limits are configured"
        )

    assert limits.max_forward_m_s is not None
    assert limits.max_right_m_s is not None
    assert limits.max_up_m_s is not None
    assert limits.max_down_m_s is not None
    assert limits.max_yaw_rate_rad_s is not None
    violations: list[str] = []
    if abs(command.forward) > limits.max_forward_m_s:
        violations.append("forward")
    if abs(command.right) > limits.max_right_m_s:
        violations.append("right")
    vertical_limit = (
        limits.max_up_m_s if command.up >= 0.0 else limits.max_down_m_s
    )
    if abs(command.up) > vertical_limit:
        violations.append("up" if command.up >= 0.0 else "down")
    if abs(command.yaw_rate) > limits.max_yaw_rate_rad_s:
        violations.append("yaw_rate")
    if violations:
        raise InvalidCommandError(
            "velocity command exceeds configured application limits: "
            + ", ".join(violations)
        )


def _validate_estimator_for_velocity(
    state: FlightState,
    command: VelocityCommand,
    *,
    now: float,
    max_status_age_s: float | None,
) -> None:
    if not state.armed or command.is_zero:
        return
    horizontal_motion = command.forward != 0.0 or command.right != 0.0
    vertical_motion = command.up != 0.0
    if horizontal_motion and not state.horizontal_velocity_valid:
        raise InvalidFlightStateError(
            "armed horizontal velocity requires a valid horizontal-velocity estimate"
        )
    if vertical_motion and not state.vertical_velocity_valid:
        raise InvalidFlightStateError(
            "armed vertical velocity requires a valid vertical-velocity estimate"
        )
    if not horizontal_motion and not vertical_motion:
        return
    if max_status_age_s is None:
        raise InvalidFlightStateError(
            "armed translation requires configured estimator-status freshness"
        )
    if not state.is_estimator_fresh(max_status_age_s, now=now):
        raise InvalidFlightStateError(
            "armed translation requires fresh estimator-status telemetry"
        )


def _validate_offboard_exit_estimator(
    state: FlightState,
    exit_mode: str,
    *,
    now: float,
    max_status_age_s: float | None,
) -> None:
    if exit_mode.strip().upper() not in _POSITION_HOLD_EXIT_MODES:
        return
    if not state.position_valid or not state.horizontal_velocity_valid:
        raise OffboardExitError(
            "POSCTL Offboard exit requires valid horizontal position and velocity"
        )
    if not state.vertical_position_valid or not state.vertical_velocity_valid:
        raise OffboardExitError(
            "POSCTL Offboard exit requires valid vertical position and velocity"
        )
    if max_status_age_s is None:
        raise OffboardExitError(
            "POSCTL Offboard exit requires configured estimator-status freshness"
        )
    if not state.is_estimator_fresh(max_status_age_s, now=now):
        raise OffboardExitError(
            "POSCTL Offboard exit requires fresh estimator-status telemetry"
        )


def _positive_timeout(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise InvalidCommandError("timeout must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise InvalidCommandError("timeout must be finite and greater than zero")
    return converted


def _positive_measurement(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise InvalidCommandError(f"{field} must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise InvalidCommandError(f"{field} must be finite and greater than zero")
    return converted
