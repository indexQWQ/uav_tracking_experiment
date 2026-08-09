"""Business-facing flight command and state types.

These types deliberately contain no MAVLink, PX4 packet, or perception-layer
objects. Coordinate semantics follow ``docs/FLIGHT_CONTROL_API.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from numbers import Real


class ConnectionState(str, Enum):
    """Lifecycle and health of the target flight-controller connection."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    STALE = "stale"
    ERROR = "error"


@dataclass(frozen=True)
class VelocityCommand:
    """Body-relative velocity intent.

    Positive axes are vehicle-forward, vehicle-right, and upward. ``yaw_rate``
    is radians per second and positive values yaw right (clockwise from above).
    """

    forward: float
    right: float
    up: float
    yaw_rate: float = 0.0

    def __post_init__(self) -> None:
        for field_name in ("forward", "right", "up", "yaw_rate"):
            value = _finite_float(getattr(self, field_name), field_name)
            object.__setattr__(self, field_name, value)

    @classmethod
    def zero(cls) -> VelocityCommand:
        """Return a command with no translational or yaw motion intent."""

        return cls(0.0, 0.0, 0.0, 0.0)

    @property
    def is_zero(self) -> bool:
        """Whether every component is exactly zero."""

        return self == self.zero()


@dataclass(frozen=True)
class FlightState:
    """Latest normalized flight state exposed to non-flight modules.

    ``timestamp`` is a monotonic-clock value for the newest state snapshot.
    Missing telemetry stays ``None`` and is never inferred from message receipt.
    """

    connection_state: ConnectionState
    timestamp: float
    estimator_timestamp: float | None = None
    armed: bool = False
    mode: str | None = None
    offboard_active: bool = False

    roll_deg: float | None = None
    pitch_deg: float | None = None
    yaw_deg: float | None = None

    battery_voltage: float | None = None
    battery_current_a: float | None = None
    battery_remaining: float | None = None
    battery_timestamp: float | None = None

    gps_fix_type: int | None = None
    satellites_visible: int | None = None

    local_position_north_m: float | None = None
    local_position_east_m: float | None = None
    local_velocity_north_m_s: float | None = None
    local_velocity_east_m_s: float | None = None
    local_velocity_down_m_s: float | None = None

    position_valid: bool = False
    velocity_valid: bool = False
    horizontal_velocity_valid: bool = False
    vertical_velocity_valid: bool = False
    vertical_position_valid: bool = False
    landed: bool | None = None
    relative_altitude_m: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.connection_state, ConnectionState):
            raise TypeError("connection_state must be a ConnectionState")

        timestamp = _finite_float(self.timestamp, "timestamp")
        if timestamp < 0.0:
            raise ValueError("timestamp must be greater than or equal to zero")
        object.__setattr__(self, "timestamp", timestamp)

        if self.estimator_timestamp is not None:
            estimator_timestamp = _finite_float(
                self.estimator_timestamp, "estimator_timestamp"
            )
            if estimator_timestamp < 0.0:
                raise ValueError(
                    "estimator_timestamp must be greater than or equal to zero"
                )
            object.__setattr__(self, "estimator_timestamp", estimator_timestamp)

        if self.battery_timestamp is not None:
            battery_timestamp = _finite_float(
                self.battery_timestamp, "battery_timestamp"
            )
            if battery_timestamp < 0.0:
                raise ValueError(
                    "battery_timestamp must be greater than or equal to zero"
                )
            object.__setattr__(self, "battery_timestamp", battery_timestamp)

        for field_name in (
            "armed",
            "offboard_active",
            "position_valid",
            "velocity_valid",
            "horizontal_velocity_valid",
            "vertical_velocity_valid",
            "vertical_position_valid",
        ):
            if not isinstance(getattr(self, field_name), bool):
                raise TypeError(f"{field_name} must be a boolean")

        if self.landed is not None and not isinstance(self.landed, bool):
            raise TypeError("landed must be a boolean or None")
        if self.mode is not None and (not isinstance(self.mode, str) or not self.mode.strip()):
            raise TypeError("mode must be a non-empty string or None")

        for field_name in (
            "roll_deg",
            "pitch_deg",
            "yaw_deg",
            "battery_voltage",
            "battery_current_a",
            "battery_remaining",
            "local_position_north_m",
            "local_position_east_m",
            "local_velocity_north_m_s",
            "local_velocity_east_m_s",
            "local_velocity_down_m_s",
            "relative_altitude_m",
        ):
            value = getattr(self, field_name)
            if value is not None:
                object.__setattr__(self, field_name, _finite_float(value, field_name))

        for field_name in ("battery_voltage", "battery_current_a"):
            value = getattr(self, field_name)
            if value is not None and value < 0.0:
                raise ValueError(f"{field_name} must be greater than or equal to zero")

        if self.battery_remaining is not None and not 0.0 <= self.battery_remaining <= 100.0:
            raise ValueError("battery_remaining must be between zero and 100")

        for field_name in ("gps_fix_type", "satellites_visible"):
            value = getattr(self, field_name)
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, int):
                    raise TypeError(f"{field_name} must be an integer or None")
                if value < 0:
                    raise ValueError(f"{field_name} must be greater than or equal to zero")

    @property
    def connected(self) -> bool:
        """Whether the latest connection state is healthy, not merely open."""

        return self.connection_state is ConnectionState.CONNECTED

    def age_s(self, now: float) -> float:
        """Return the age of this snapshot using the same monotonic clock."""

        current = _finite_float(now, "now")
        if current < self.timestamp:
            raise ValueError("now must not be earlier than timestamp")
        return current - self.timestamp

    def is_fresh(self, max_age_s: float, *, now: float) -> bool:
        """Return whether the snapshot age is within ``max_age_s``."""

        maximum_age = _finite_float(max_age_s, "max_age_s")
        if maximum_age < 0.0:
            raise ValueError("max_age_s must be greater than or equal to zero")
        return self.age_s(now) <= maximum_age

    def estimator_age_s(self, now: float) -> float | None:
        """Return estimator-status age, or ``None`` before any status arrives."""

        if self.estimator_timestamp is None:
            return None
        current = _finite_float(now, "now")
        if current < self.estimator_timestamp:
            raise ValueError("now must not be earlier than estimator_timestamp")
        return current - self.estimator_timestamp

    def is_estimator_fresh(self, max_age_s: float, *, now: float) -> bool:
        """Return whether estimator status exists and is within ``max_age_s``."""

        maximum_age = _finite_float(max_age_s, "max_age_s")
        if maximum_age < 0.0:
            raise ValueError("max_age_s must be greater than or equal to zero")
        age = self.estimator_age_s(now)
        return age is not None and age <= maximum_age

    def battery_age_s(self, now: float) -> float | None:
        """Return battery-telemetry age, or ``None`` before any status arrives."""

        if self.battery_timestamp is None:
            return None
        current = _finite_float(now, "now")
        if current < self.battery_timestamp:
            raise ValueError("now must not be earlier than battery_timestamp")
        return current - self.battery_timestamp

    def is_battery_fresh(self, max_age_s: float, *, now: float) -> bool:
        """Return whether battery telemetry exists and is within ``max_age_s``."""

        maximum_age = _finite_float(max_age_s, "max_age_s")
        if maximum_age < 0.0:
            raise ValueError("max_age_s must be greater than or equal to zero")
        age = self.battery_age_s(now)
        return age is not None and age <= maximum_age


def _finite_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{field_name} must be a real number")
    converted = float(value)
    if not math.isfinite(converted):
        raise ValueError(f"{field_name} must be finite")
    return converted
