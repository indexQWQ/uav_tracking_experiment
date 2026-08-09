"""Public FlightController exception hierarchy."""


class FlightControlError(Exception):
    """Base error exposed by FlightController to Mission or other callers."""


class ConnectionTimeoutError(FlightControlError):
    """The target flight controller did not become healthy before timeout."""


class CommandRejectedError(FlightControlError):
    """PX4 acknowledged a command but rejected it."""


class CommandTimeoutError(FlightControlError):
    """A command ACK or required state transition did not complete in time."""


class OffboardStartError(FlightControlError):
    """The requested Offboard lifecycle could not be started safely."""


class OffboardExitError(FlightControlError):
    """The active Offboard lifecycle could not be exited safely."""


class InvalidFlightStateError(FlightControlError):
    """The requested operation is not allowed in the current flight state."""


class InvalidCommandError(FlightControlError):
    """A public flight command is malformed or exceeds configured limits."""
