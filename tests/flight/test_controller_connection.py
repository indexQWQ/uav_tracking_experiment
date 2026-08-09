"""F1-5 tests for FlightController connection, state, and safe close."""

from __future__ import annotations

import unittest

from uav_tracking.flight.backend import (
    BackendConnectionError,
    BackendOperation,
    BackendTimeoutError,
)
from uav_tracking.flight.config import load_flight_config
from uav_tracking.flight.controller import FlightController
from uav_tracking.flight.errors import (
    ConnectionTimeoutError,
    FlightControlError,
    InvalidCommandError,
    InvalidFlightStateError,
)
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.types import ConnectionState, FlightState


class StateReadFailureBackend(FakeFlightBackend):
    def get_state(self) -> FlightState:
        raise BackendConnectionError("receiver failed")


class PartialOpenTimeoutBackend(FakeFlightBackend):
    def connect(self, timeout: float) -> None:
        super().connect(timeout)
        raise BackendTimeoutError("heartbeat became unavailable")


class UnhealthyConnectBackend(FakeFlightBackend):
    def connect(self, timeout: float) -> None:
        super().connect(timeout)
        self.inject_state(FlightState(ConnectionState.STALE, timestamp=100.0))


class FlightControllerConnectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_flight_config()
        self.backend = FakeFlightBackend(self.config.connection, clock=lambda: 100.0)
        self.controller = FlightController(self.config, backend=self.backend)

    def test_construction_has_no_io_side_effects(self) -> None:
        self.assertFalse(self.backend.is_open)
        self.assertEqual((), self.backend.calls)
        self.assertFalse(self.controller.is_connected())

    def test_connect_only_establishes_connection(self) -> None:
        self.controller.connect()

        self.assertTrue(self.controller.is_connected())
        self.assertEqual(
            (BackendOperation.CONNECT,),
            tuple(call.operation for call in self.backend.calls),
        )
        state = self.controller.get_state()
        self.assertFalse(state.armed)
        self.assertFalse(state.offboard_active)

    def test_connect_timeout_is_translated_and_leaves_no_open_backend(self) -> None:
        self.backend.set_failure(
            BackendOperation.CONNECT,
            BackendTimeoutError("target heartbeat timeout"),
        )

        with self.assertRaises(ConnectionTimeoutError):
            self.controller.connect(2.0)

        self.assertFalse(self.backend.is_open)
        self.assertFalse(self.controller.is_connected())

    def test_partial_open_timeout_is_cleaned_up(self) -> None:
        backend = PartialOpenTimeoutBackend(self.config.connection, clock=lambda: 100.0)
        controller = FlightController(self.config, backend=backend)

        with self.assertRaises(ConnectionTimeoutError):
            controller.connect(2.0)

        self.assertFalse(backend.is_open)
        self.assertEqual(
            (BackendOperation.CONNECT, BackendOperation.CLOSE),
            tuple(call.operation for call in backend.calls),
        )

    def test_backend_returning_unhealthy_state_is_closed_and_rejected(self) -> None:
        backend = UnhealthyConnectBackend(self.config.connection, clock=lambda: 100.0)
        controller = FlightController(self.config, backend=backend)

        with self.assertRaisesRegex(ConnectionTimeoutError, "heartbeat is not healthy"):
            controller.connect()

        self.assertFalse(backend.is_open)

    def test_connect_rejects_invalid_timeout_before_backend_io(self) -> None:
        for value in (None, True, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(InvalidCommandError):
                    self.controller.connect(value)  # type: ignore[arg-type]
        self.assertEqual((), self.backend.calls)

    def test_connect_backend_failure_is_translated(self) -> None:
        self.backend.set_failure(
            BackendOperation.CONNECT,
            BackendConnectionError("serial open failed"),
        )

        with self.assertRaisesRegex(FlightControlError, "unable to connect"):
            self.controller.connect()

    def test_double_connect_is_rejected_without_reopening(self) -> None:
        self.controller.connect()

        with self.assertRaises(InvalidFlightStateError):
            self.controller.connect()

        self.assertEqual(
            1,
            sum(call.operation is BackendOperation.CONNECT for call in self.backend.calls),
        )

    def test_connection_health_uses_normalized_state_not_open_object(self) -> None:
        self.controller.connect()
        self.assertTrue(self.backend.is_open)

        self.backend.inject_state(FlightState(ConnectionState.STALE, timestamp=101.0))
        self.assertFalse(self.controller.is_connected())

        self.backend.inject_state(FlightState(ConnectionState.ERROR, timestamp=102.0))
        self.assertFalse(self.controller.is_connected())

    def test_get_state_exposes_normalized_snapshot(self) -> None:
        self.controller.connect()
        expected = FlightState(
            ConnectionState.CONNECTED,
            timestamp=101.0,
            armed=False,
            mode="STABILIZED",
            battery_voltage=15.2,
            gps_fix_type=3,
            position_valid=True,
            velocity_valid=True,
            landed=True,
        )
        self.backend.inject_state(expected)

        self.assertIs(expected, self.controller.get_state())

    def test_state_read_failure_is_translated(self) -> None:
        backend = StateReadFailureBackend(self.config.connection, clock=lambda: 100.0)
        controller = FlightController(self.config, backend=backend)

        with self.assertRaisesRegex(FlightControlError, "read flight-controller state"):
            controller.get_state()

    def test_safe_close_only_releases_backend(self) -> None:
        self.controller.connect()
        self.backend.clear_calls()

        self.controller.close()

        self.assertFalse(self.backend.is_open)
        self.assertFalse(self.controller.is_connected())
        self.assertEqual(
            (BackendOperation.CLOSE,),
            tuple(call.operation for call in self.backend.calls),
        )

    def test_close_is_idempotent_when_resources_are_not_open(self) -> None:
        self.controller.close()
        self.controller.close()

        self.assertEqual((), self.backend.calls)

    def test_close_refuses_armed_offboard_or_airborne_states(self) -> None:
        unsafe_states = (
            FlightState(ConnectionState.CONNECTED, 101.0, armed=True, landed=True),
            FlightState(
                ConnectionState.CONNECTED,
                101.0,
                mode="OFFBOARD",
                offboard_active=True,
                landed=True,
            ),
            FlightState(ConnectionState.CONNECTED, 101.0, landed=False),
        )

        for state in unsafe_states:
            with self.subTest(state=state):
                backend = FakeFlightBackend(self.config.connection, clock=lambda: 100.0)
                controller = FlightController(self.config, backend=backend)
                controller.connect()
                backend.inject_state(state)
                backend.clear_calls()

                with self.assertRaises(InvalidFlightStateError):
                    controller.close()

                self.assertTrue(backend.is_open)
                self.assertEqual((), backend.calls)

    def test_close_failure_is_translated_without_implicit_commands(self) -> None:
        self.controller.connect()
        self.backend.clear_calls()
        self.backend.set_failure(
            BackendOperation.CLOSE,
            BackendConnectionError("serial close failed"),
        )

        with self.assertRaisesRegex(FlightControlError, "close flight backend"):
            self.controller.close()

        self.assertEqual(
            (BackendOperation.CLOSE,),
            tuple(call.operation for call in self.backend.calls),
        )

    def test_rejects_backend_with_different_connection_config(self) -> None:
        other_config = type(self.config.connection)(
            device="fake://other",
            baud=self.config.connection.baud,
            system_id=self.config.connection.system_id,
            component_id=self.config.connection.component_id,
            heartbeat_timeout_s=self.config.connection.heartbeat_timeout_s,
        )
        backend = FakeFlightBackend(other_config)

        with self.assertRaisesRegex(ValueError, "must match"):
            FlightController(self.config, backend=backend)


if __name__ == "__main__":
    unittest.main()
