"""F1-12 tests for software-only takeoff and controlled-land abstractions."""

from __future__ import annotations

from dataclasses import replace
from threading import Lock
import time
import unittest

from uav_tracking.flight.backend import (
    BackendOperation,
    BackendTimeoutError,
    CommandResult,
    CommandStatus,
)
from uav_tracking.flight.config import load_flight_config
from uav_tracking.flight.controller import FlightController
from uav_tracking.flight.errors import (
    CommandRejectedError,
    CommandTimeoutError,
    FlightControlError,
    InvalidCommandError,
    InvalidFlightStateError,
)
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.types import ConnectionState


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


class FlightTransitionBackend(FakeFlightBackend):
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

    def send_takeoff(self, relative_height_m: float, timeout: float) -> CommandResult:
        baseline = self.get_state().relative_altitude_m
        result = super().send_takeoff(relative_height_m, timeout)
        if result.acknowledged and baseline is not None:
            self.inject_state(
                replace(
                    self.get_state(),
                    landed=False,
                    relative_altitude_m=baseline + relative_height_m,
                )
            )
        return result

    def send_land(self, timeout: float) -> CommandResult:
        result = super().send_land(timeout)
        if result.acknowledged:
            self.inject_state(
                replace(
                    self.get_state(),
                    mode="LAND",
                    offboard_active=False,
                    landed=True,
                )
            )
        return result


class AutoDisarmLandBackend(FlightTransitionBackend):
    def send_land(self, timeout: float) -> CommandResult:
        result = super().send_land(timeout)
        if result.acknowledged:
            self.inject_state(replace(self.get_state(), armed=False))
        return result


class LinkLossAfterTakeoffAckBackend(FakeFlightBackend):
    def send_takeoff(self, relative_height_m: float, timeout: float) -> CommandResult:
        result = super().send_takeoff(relative_height_m, timeout)
        self.inject_state(
            replace(self.get_state(), connection_state=ConnectionState.STALE)
        )
        return result


class LinkLossAfterLandAckBackend(FakeFlightBackend):
    def send_land(self, timeout: float) -> CommandResult:
        result = super().send_land(timeout)
        self.inject_state(
            replace(self.get_state(), connection_state=ConnectionState.STALE)
        )
        return result


class FlightControllerTakeoffLandTests(unittest.TestCase):
    def setUp(self) -> None:
        base = load_flight_config()
        self.config = replace(
            base,
            offboard=replace(
                base.offboard, send_rate_hz=100.0, exit_mode="STABILIZED"
            ),
        )
        self.clock = ManualClock()

    def build(self, backend_type=FlightTransitionBackend):
        backend = backend_type(self.config.connection, clock=self.clock)
        controller = FlightController(
            self.config,
            backend=backend,
            clock=self.clock,
            sleeper=self.clock.sleep,
        )
        return controller, backend

    def connected(self, backend_type=FlightTransitionBackend):
        controller, backend = self.build(backend_type)
        controller.connect()
        backend.clear_calls()
        return controller, backend

    def test_takeoff_confirms_liftoff_and_relative_target_height(self) -> None:
        controller, backend = self.connected()
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=10.0,
                vertical_position_valid=True,
            )
        )

        controller.takeoff(1.5, 8.0)

        state = controller.get_state()
        self.assertFalse(state.landed)
        self.assertEqual(11.5, state.relative_altitude_m)
        self.assertTrue(state.armed)
        self.assertEqual(BackendOperation.TAKEOFF, backend.calls[-1].operation)
        self.assertEqual(1.5, backend.calls[-1].payload[0])

    def test_takeoff_rejects_invalid_height_and_timeout_before_io(self) -> None:
        controller, backend = self.build()
        invalid = (None, True, 0.0, -1.0, float("nan"), float("inf"))

        for value in invalid:
            with self.subTest(height=value):
                with self.assertRaises(InvalidCommandError):
                    controller.takeoff(value, 8.0)  # type: ignore[arg-type]
            with self.subTest(timeout=value):
                with self.assertRaises(InvalidCommandError):
                    controller.takeoff(1.5, value)  # type: ignore[arg-type]

        self.assertEqual((), backend.calls)

    def test_takeoff_requires_safe_known_state_and_altitude_telemetry(self) -> None:
        controller, backend = self.connected()
        cases = (
            replace(
                backend.get_state(),
                armed=False,
                landed=True,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            ),
            replace(
                backend.get_state(),
                armed=True,
                landed=False,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            ),
            replace(
                backend.get_state(),
                armed=True,
                landed=None,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            ),
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                mode="OFFBOARD",
                offboard_active=True,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            ),
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=None,
                vertical_position_valid=True,
            ),
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=0.0,
                vertical_position_valid=False,
            ),
        )

        for state in cases:
            with self.subTest(state=state):
                backend.inject_state(state)
                backend.clear_calls()
                with self.assertRaises(InvalidFlightStateError):
                    controller.takeoff(1.0, 2.0)
                self.assertEqual((), backend.calls)

    def test_takeoff_ack_is_not_target_height_confirmation(self) -> None:
        controller, backend = self.connected(FakeFlightBackend)
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=4.0,
                vertical_position_valid=True,
            )
        )

        with self.assertRaisesRegex(CommandTimeoutError, "takeoff target"):
            controller.takeoff(1.0, 0.11)

    def test_takeoff_rejection_timeout_and_link_loss_are_explicit(self) -> None:
        controller, backend = self.connected(FakeFlightBackend)
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            )
        )
        backend.set_command_result(
            BackendOperation.TAKEOFF,
            CommandResult(CommandStatus.DENIED, "takeoff unavailable"),
        )
        with self.assertRaisesRegex(CommandRejectedError, "takeoff unavailable"):
            controller.takeoff(1.0, 2.0)

        backend.set_failure(
            BackendOperation.TAKEOFF, BackendTimeoutError("ACK missing")
        )
        with self.assertRaisesRegex(CommandTimeoutError, "COMMAND_ACK"):
            controller.takeoff(1.0, 2.0)

        controller, backend = self.connected(LinkLossAfterTakeoffAckBackend)
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                landed=True,
                relative_altitude_m=0.0,
                vertical_position_valid=True,
            )
        )
        with self.assertRaisesRegex(FlightControlError, "connection became unhealthy"):
            controller.takeoff(1.0, 2.0)

    def test_land_uses_normal_command_and_does_not_disarm(self) -> None:
        controller, backend = self.connected()
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )

        controller.land(8.0)

        state = controller.get_state()
        self.assertTrue(state.landed)
        self.assertTrue(state.armed)
        self.assertEqual("LAND", state.mode)
        self.assertEqual(
            (BackendOperation.LAND,),
            tuple(call.operation for call in backend.calls),
        )

    def test_land_from_offboard_zeros_then_stops_sender_after_mode_exit(self) -> None:
        controller, backend = self.connected()
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )
        controller.start_offboard()
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )
        backend.clear_calls()

        controller.land(8.0)

        operations = tuple(call.operation for call in backend.calls)
        self.assertIn(BackendOperation.VELOCITY, operations)
        self.assertEqual(BackendOperation.LAND, operations[-1])
        self.assertNotIn(BackendOperation.DISARM, operations)
        count = len(backend.calls)
        time.sleep(0.04)
        self.assertEqual(count, len(backend.calls))
        self.assertTrue(controller.get_state().landed)

    def test_land_allows_px4_auto_disarm_without_sending_disarm(self) -> None:
        controller, backend = self.connected(AutoDisarmLandBackend)
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )

        controller.land(8.0)

        self.assertFalse(controller.get_state().armed)
        self.assertEqual(
            (BackendOperation.LAND,),
            tuple(call.operation for call in backend.calls),
        )

    def test_land_is_noop_when_already_landed(self) -> None:
        controller, backend = self.connected()
        backend.inject_state(replace(backend.get_state(), landed=True))

        controller.land(2.0)

        self.assertEqual((), backend.calls)

    def test_land_rejects_unknown_or_disarmed_airborne_state(self) -> None:
        controller, backend = self.connected()
        states = (
            replace(backend.get_state(), armed=True, landed=None),
            replace(backend.get_state(), armed=False, landed=False),
        )

        for state in states:
            with self.subTest(state=state):
                backend.inject_state(state)
                backend.clear_calls()
                with self.assertRaises(InvalidFlightStateError):
                    controller.land(2.0)
                self.assertEqual((), backend.calls)

    def test_land_rejects_invalid_timeout_before_state_or_backend_io(self) -> None:
        controller, backend = self.build()
        invalid = (None, True, 0.0, -1.0, float("nan"), float("inf"))

        for value in invalid:
            with self.subTest(timeout=value):
                with self.assertRaises(InvalidCommandError):
                    controller.land(value)  # type: ignore[arg-type]

        self.assertEqual((), backend.calls)

    def test_land_rejection_ack_timeout_and_state_timeout_are_explicit(self) -> None:
        controller, backend = self.connected(FakeFlightBackend)
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )
        backend.set_command_result(
            BackendOperation.LAND,
            CommandResult(CommandStatus.DENIED, "landing denied"),
        )
        with self.assertRaisesRegex(CommandRejectedError, "landing denied"):
            controller.land(2.0)

        backend.set_failure(
            BackendOperation.LAND, BackendTimeoutError("ACK missing")
        )
        with self.assertRaisesRegex(CommandTimeoutError, "COMMAND_ACK"):
            controller.land(2.0)

        backend.set_failure(BackendOperation.LAND, None)
        backend.set_command_result(
            BackendOperation.LAND, CommandResult(CommandStatus.ACCEPTED)
        )
        with self.assertRaisesRegex(CommandTimeoutError, "land state confirmation"):
            controller.land(0.11)

        controller, backend = self.connected(LinkLossAfterLandAckBackend)
        backend.inject_state(
            replace(backend.get_state(), armed=True, landed=False)
        )
        with self.assertRaisesRegex(FlightControlError, "connection became unhealthy"):
            controller.land(2.0)


if __name__ == "__main__":
    unittest.main()
