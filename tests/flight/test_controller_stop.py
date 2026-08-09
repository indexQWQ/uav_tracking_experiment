"""F1-11 tests for confirmed zero-motion stop semantics."""

from __future__ import annotations

from dataclasses import replace
from threading import Lock
import time
import unittest

from uav_tracking.flight.backend import (
    BackendConnectionError,
    BackendOperation,
    CommandResult,
)
from uav_tracking.flight.config import VelocityLimits, load_flight_config
from uav_tracking.flight.controller import FlightController
from uav_tracking.flight.errors import FlightControlError, InvalidFlightStateError
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.types import ConnectionState, VelocityCommand


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self._now = now
        self._lock = Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def sleep(self, duration: float) -> None:
        with self._lock:
            self._now += duration


class ModeTransitionBackend(FakeFlightBackend):
    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        result = super().request_mode(mode, timeout)
        if result.acknowledged:
            normalized = mode.strip().upper()
            self.inject_state(
                replace(
                    self.get_state(),
                    mode=normalized,
                    offboard_active=normalized == "OFFBOARD",
                )
            )
        return result


class FlightControllerStopTests(unittest.TestCase):
    def setUp(self) -> None:
        base = load_flight_config()
        self.config = replace(
            base,
            offboard=replace(
                base.offboard,
                send_rate_hz=100.0,
                command_timeout_s=0.2,
                exit_mode="STABILIZED",
            ),
            limits=VelocityLimits(1.0, 1.0, 0.5, 0.4, 0.3),
        )
        self.clock = ManualClock()

    def build(self, *, config=None):
        selected = config or self.config
        backend = ModeTransitionBackend(selected.connection, clock=self.clock)
        controller = FlightController(
            selected,
            backend=backend,
            clock=self.clock,
            sleeper=self.clock.sleep,
        )
        return controller, backend

    def connect_offboard(self, *, config=None):
        controller, backend = self.build(config=config)
        controller.connect()
        backend.inject_state(replace(backend.get_state(), landed=True))
        controller.start_offboard()
        self.addCleanup(self.cleanup_sender, controller, backend)
        return controller, backend

    def cleanup_sender(self, controller, backend) -> None:
        if not backend.is_open:
            return
        backend.set_failure(BackendOperation.VELOCITY, None)
        backend.inject_state(
            replace(
                backend.get_state(),
                connection_state=ConnectionState.CONNECTED,
                armed=False,
                landed=True,
                mode="STABILIZED",
                offboard_active=False,
            )
        )
        controller.stop_offboard()

    def test_stop_confirms_zero_without_changing_flight_lifecycle_state(self) -> None:
        controller, backend = self.connect_offboard()
        command = VelocityCommand(0.4, -0.2, 0.1, 0.05)
        controller.set_velocity(
            command.forward, command.right, command.up, command.yaw_rate
        )
        self.assertTrue(
            _wait_until(lambda: any(call.payload == command for call in backend.calls))
        )
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )
        backend.clear_calls()

        result = controller.stop()

        self.assertIsNone(result)
        self.assertTrue(
            any(
                isinstance(call.payload, VelocityCommand) and call.payload.is_zero
                for call in backend.calls
            )
        )
        self.assertTrue(
            all(call.operation is BackendOperation.VELOCITY for call in backend.calls)
        )
        state = controller.get_state()
        self.assertTrue(state.connected)
        self.assertTrue(state.armed)
        self.assertTrue(state.offboard_active)
        self.assertFalse(state.landed)

    def test_sender_continues_after_stop(self) -> None:
        controller, backend = self.connect_offboard()
        backend.clear_calls()

        controller.stop()
        count = len(backend.calls)
        time.sleep(0.04)

        self.assertGreater(len(backend.calls), count)
        self.assertTrue(
            all(
                isinstance(call.payload, VelocityCommand) and call.payload.is_zero
                for call in backend.calls
            )
        )

    def test_repeated_stop_is_idempotent_and_each_zero_is_confirmed(self) -> None:
        controller, backend = self.connect_offboard()
        backend.clear_calls()

        controller.stop()
        first_count = len(backend.calls)
        controller.stop()

        self.assertGreater(len(backend.calls), first_count)
        self.assertTrue(controller.get_state().offboard_active)

    def test_stop_works_with_formal_incomplete_velocity_limits(self) -> None:
        base = load_flight_config()
        config = replace(
            base,
            offboard=replace(
                base.offboard,
                send_rate_hz=100.0,
                command_timeout_s=0.2,
                exit_mode="STABILIZED",
            ),
        )
        controller, backend = self.connect_offboard(config=config)
        backend.clear_calls()

        controller.stop()

        self.assertTrue(
            any(
                isinstance(call.payload, VelocityCommand) and call.payload.is_zero
                for call in backend.calls
            )
        )

    def test_stop_requires_connection_and_active_offboard(self) -> None:
        controller, backend = self.build()
        with self.assertRaises(InvalidFlightStateError):
            controller.stop()

        controller.connect()
        backend.clear_calls()
        with self.assertRaisesRegex(InvalidFlightStateError, "Offboard"):
            controller.stop()
        self.assertEqual((), backend.calls)

    def test_sender_write_failure_does_not_report_stop_success(self) -> None:
        controller, backend = self.connect_offboard()
        command = VelocityCommand(0.3, 0.0, 0.0)
        controller.set_velocity(command.forward, command.right, command.up)
        self.assertTrue(
            _wait_until(lambda: any(call.payload == command for call in backend.calls))
        )
        backend.clear_calls()
        backend.set_failure(
            BackendOperation.VELOCITY,
            BackendConnectionError("injected zero delivery failure"),
        )

        with self.assertRaisesRegex(FlightControlError, "not confirmed"):
            controller.stop()

        self.assertTrue(
            all(call.operation is BackendOperation.VELOCITY for call in backend.calls)
        )
        self.assertTrue(controller.get_state().offboard_active)

    def test_delivery_timeout_is_explicit_and_does_not_stop_sender(self) -> None:
        config = replace(
            self.config,
            offboard=replace(
                self.config.offboard, send_rate_hz=3.0, command_timeout_s=0.02
            ),
        )
        controller, backend = self.connect_offboard(config=config)
        backend.clear_calls()

        with self.assertRaisesRegex(FlightControlError, "not confirmed"):
            controller.stop()

        self.assertTrue(controller.get_state().offboard_active)
        self.assertEqual((), backend.calls)
        self.assertTrue(
            _wait_until(
                lambda: any(
                    isinstance(call.payload, VelocityCommand)
                    and call.payload.is_zero
                    for call in backend.calls
                ),
                timeout=0.5,
            )
        )


def _wait_until(predicate, timeout: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


if __name__ == "__main__":
    unittest.main()
