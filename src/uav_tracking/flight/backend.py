"""Internal backend contract between FlightController and a flight transport.

The contract uses normalized project types only. Concrete backends are
responsible for translating transport-specific messages and acknowledgements.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from .config import ConnectionConfig
from .types import FlightState, VelocityCommand


class BackendError(Exception):
    """Base error raised by an internal flight backend."""


class BackendConnectionError(BackendError):
    """The backend cannot use the configured control connection."""


class BackendTimeoutError(BackendError):
    """A backend operation did not complete before its timeout."""


class BackendCommandError(BackendError):
    """A command could not be encoded, sent, or acknowledged."""


class CommandStatus(str, Enum):
    """Transport-independent command acknowledgement status."""

    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    TEMPORARILY_REJECTED = "temporarily_rejected"
    DENIED = "denied"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class CommandResult:
    """Normalized command acknowledgement returned by a backend."""

    status: CommandStatus
    detail: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, CommandStatus):
            raise TypeError("status must be a CommandStatus")
        if self.detail is not None and (
            not isinstance(self.detail, str) or not self.detail.strip()
        ):
            raise TypeError("detail must be a non-empty string or None")

    @property
    def accepted(self) -> bool:
        """Whether the command was accepted, not whether state changed."""

        return self.status is CommandStatus.ACCEPTED

    @property
    def acknowledged(self) -> bool:
        """Whether the ACK permits waiting for subsequent state confirmation."""

        return self.status in (CommandStatus.ACCEPTED, CommandStatus.IN_PROGRESS)


class BackendOperation(str, Enum):
    """Operations recorded/configured by test backends."""

    CONNECT = "connect"
    CLOSE = "close"
    ARM = "arm"
    DISARM = "disarm"
    SET_MODE = "set_mode"
    VELOCITY = "velocity"
    TAKEOFF = "takeoff"
    LAND = "land"


@dataclass(frozen=True)
class BackendCall:
    """One backend call captured by a fake or diagnostic backend."""

    operation: BackendOperation
    timestamp: float
    payload: object | None = None


@runtime_checkable
class FlightBackend(Protocol):
    """Internal dependency-injection boundary used by FlightController."""

    @property
    def connection_config(self) -> ConnectionConfig:
        """Return the immutable target connection configuration."""

    @property
    def is_open(self) -> bool:
        """Whether backend resources are open, not whether heartbeat is healthy."""

    def connect(self, timeout: float) -> None:
        """Open resources and establish a healthy target heartbeat."""

    def close(self) -> None:
        """Release backend resources without LAND, DISARM, or Kill side effects."""

    def get_state(self) -> FlightState:
        """Return the latest normalized immutable state snapshot."""

    def send_arm(self, timeout: float) -> CommandResult:
        """Send a normal arm request and return its normalized ACK."""

    def send_disarm(self, timeout: float) -> CommandResult:
        """Send a normal disarm request and return its normalized ACK."""

    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        """Request a named PX4 mode and return its normalized ACK."""

    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        """Send one body-relative velocity setpoint."""

    def send_takeoff(self, relative_height_m: float, timeout: float) -> CommandResult:
        """Request normal PX4 takeoff to a relative height."""

    def send_land(self, timeout: float) -> CommandResult:
        """Request normal PX4 controlled landing."""
