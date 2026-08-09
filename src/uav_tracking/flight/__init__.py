"""Public FlightController types, configuration, and errors.

The pymavlink dependency is loaded only when the real backend connects, so this
package remains usable in unit tests without pymavlink installed.
"""

from .config import (
    DEFAULT_FLIGHT_CONFIG_PATH,
    ConnectionConfig,
    EstimatorConfig,
    FlightConfig,
    FlightConfigError,
    JetsonDeploymentConfig,
    OffboardConfig,
    RouterConfig,
    VelocityLimits,
    load_flight_config,
)
from .controller import FlightController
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
from .types import ConnectionState, FlightState, VelocityCommand

__all__ = [
    "DEFAULT_FLIGHT_CONFIG_PATH",
    "ConnectionConfig",
    "ConnectionState",
    "ConnectionTimeoutError",
    "CommandRejectedError",
    "CommandTimeoutError",
    "EstimatorConfig",
    "FlightConfig",
    "FlightConfigError",
    "FlightControlError",
    "FlightController",
    "FlightState",
    "InvalidCommandError",
    "InvalidFlightStateError",
    "JetsonDeploymentConfig",
    "OffboardConfig",
    "OffboardExitError",
    "OffboardStartError",
    "RouterConfig",
    "VelocityCommand",
    "VelocityLimits",
    "load_flight_config",
]
