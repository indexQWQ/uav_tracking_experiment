"""F1-3 tests for the backend contract and hardware-free fake backend."""

from __future__ import annotations

import unittest

from uav_tracking.flight.backend import (
    BackendCommandError,
    BackendConnectionError,
    BackendOperation,
    BackendTimeoutError,
    CommandResult,
    CommandStatus,
    FlightBackend,
)
from uav_tracking.flight.config import ConnectionConfig
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.types import ConnectionState, FlightState, VelocityCommand


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeFlightBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = ManualClock()
        self.connection = ConnectionConfig(
            device="fake://pixhawk",
            baud=921600,
            system_id=1,
            component_id=1,
            heartbeat_timeout_s=3.0,
        )
        self.backend = FakeFlightBackend(self.connection, clock=self.clock)

    def test_implements_backend_contract_without_opening_on_construction(self) -> None:
        self.assertIsInstance(self.backend, FlightBackend)
        self.assertFalse(self.backend.is_open)
        self.assertEqual(ConnectionState.DISCONNECTED, self.backend.get_state().connection_state)
        self.assertEqual((), self.backend.calls)

    def test_connect_and_close_only_change_connection_lifecycle(self) -> None:
        initial = FlightState(
            ConnectionState.DISCONNECTED,
            timestamp=self.clock.now,
            armed=True,
            mode="OFFBOARD",
            offboard_active=True,
            landed=False,
        )
        backend = FakeFlightBackend(self.connection, clock=self.clock, initial_state=initial)

        backend.connect(10.0)
        backend.close()

        state = backend.get_state()
        self.assertFalse(backend.is_open)
        self.assertFalse(state.connected)
        self.assertTrue(state.armed)
        self.assertTrue(state.offboard_active)
        self.assertEqual(
            (BackendOperation.CONNECT, BackendOperation.CLOSE),
            tuple(call.operation for call in backend.calls),
        )

    def test_accepted_ack_does_not_claim_arm_state_transition(self) -> None:
        self.backend.connect(10.0)

        result = self.backend.send_arm(8.0)

        self.assertTrue(result.accepted)
        self.assertTrue(result.acknowledged)
        self.assertFalse(self.backend.get_state().armed)

    def test_returns_configured_rejection_without_mutating_state(self) -> None:
        self.backend.connect(10.0)
        self.backend.set_command_result(
            BackendOperation.ARM,
            CommandResult(CommandStatus.DENIED, "preflight check failed"),
        )

        result = self.backend.send_arm(8.0)

        self.assertFalse(result.accepted)
        self.assertFalse(result.acknowledged)
        self.assertEqual("preflight check failed", result.detail)
        self.assertFalse(self.backend.get_state().armed)

    def test_in_progress_ack_allows_later_state_confirmation(self) -> None:
        result = CommandResult(CommandStatus.IN_PROGRESS)

        self.assertFalse(result.accepted)
        self.assertTrue(result.acknowledged)

    def test_filters_heartbeat_by_configured_system_and_component(self) -> None:
        self.backend.connect(10.0)
        self.assertFalse(
            self.backend.inject_heartbeat(
                system_id=2,
                component_id=1,
                armed=True,
                mode="OFFBOARD",
                offboard_active=True,
            )
        )
        self.assertFalse(self.backend.get_state().armed)

        self.clock.now = 101.0
        self.assertTrue(
            self.backend.inject_heartbeat(
                system_id=1,
                component_id=1,
                armed=True,
                mode="OFFBOARD",
                offboard_active=True,
            )
        )
        state = self.backend.get_state()
        self.assertTrue(state.armed)
        self.assertTrue(state.offboard_active)
        self.assertEqual(101.0, state.timestamp)

        with self.assertRaises(TypeError):
            self.backend.inject_heartbeat(
                system_id=True,  # type: ignore[arg-type]
                component_id=1,
                armed=False,
                mode=None,
                offboard_active=False,
            )

    def test_records_body_relative_velocity_without_state_side_effects(self) -> None:
        self.backend.connect(10.0)
        command = VelocityCommand(1.0, -0.5, 0.25, 0.2)

        self.backend.send_velocity_setpoint(command)

        call = self.backend.calls[-1]
        self.assertEqual(BackendOperation.VELOCITY, call.operation)
        self.assertIs(command, call.payload)
        self.assertFalse(self.backend.get_state().offboard_active)

    def test_rejects_commands_when_connection_is_not_healthy(self) -> None:
        with self.assertRaises(BackendConnectionError):
            self.backend.send_arm(8.0)

        self.backend.connect(10.0)
        self.backend.inject_state(FlightState(ConnectionState.STALE, self.clock.now))
        with self.assertRaises(BackendConnectionError):
            self.backend.send_velocity_setpoint(VelocityCommand.zero())

    def test_propagates_injected_backend_failure(self) -> None:
        error = BackendTimeoutError("target heartbeat timeout")
        self.backend.set_failure(BackendOperation.CONNECT, error)

        with self.assertRaises(BackendTimeoutError) as raised:
            self.backend.connect(10.0)

        self.assertIs(error, raised.exception)
        self.assertFalse(self.backend.is_open)

    def test_validates_mode_height_timeout_and_command_types(self) -> None:
        self.backend.connect(10.0)

        invalid_calls = (
            lambda: self.backend.request_mode("", 5.0),
            lambda: self.backend.send_takeoff(0.0, 5.0),
            lambda: self.backend.send_land(float("nan")),
            lambda: self.backend.send_velocity_setpoint("forward"),  # type: ignore[arg-type]
        )
        for call in invalid_calls:
            with self.subTest(call=call):
                with self.assertRaises(BackendCommandError):
                    call()

    def test_close_does_not_send_land_disarm_or_velocity(self) -> None:
        self.backend.connect(10.0)
        self.backend.clear_calls()

        self.backend.close()

        self.assertEqual((BackendOperation.CLOSE,), tuple(call.operation for call in self.backend.calls))


if __name__ == "__main__":
    unittest.main()
