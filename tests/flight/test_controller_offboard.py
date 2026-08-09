"""F1-7 tests for safe Offboard entry, exit, and zero-setpoint continuity."""

from __future__ import annotations

from dataclasses import replace
import time
import unittest

from uav_tracking.flight.backend import (
    BackendConnectionError,
    BackendOperation,
    CommandResult,
    CommandStatus,
)
from uav_tracking.flight.config import load_flight_config
from uav_tracking.flight.controller import FlightController
from uav_tracking.flight.errors import (
    InvalidCommandError,
    InvalidFlightStateError,
    OffboardExitError,
    OffboardStartError,
)
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.types import ConnectionState, VelocityCommand


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, duration: float) -> None:
        self.sleeps.append(duration)
        self.now += duration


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


class LinkLossOnModeRequestBackend(FakeFlightBackend):
    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        result = super().request_mode(mode, timeout)
        self.inject_state(
            replace(self.get_state(), connection_state=ConnectionState.STALE)
        )
        return result


class EntryOnlyTransitionBackend(FakeFlightBackend):
    def request_mode(self, mode: str, timeout: float) -> CommandResult:
        result = super().request_mode(mode, timeout)
        if result.acknowledged and mode.strip().upper() == "OFFBOARD":
            self.inject_state(
                replace(self.get_state(), mode="OFFBOARD", offboard_active=True)
            )
        return result


class FailSecondSetpointBackend(ModeTransitionBackend):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._setpoint_count = 0

    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        self._setpoint_count += 1
        if self._setpoint_count >= 2:
            raise BackendConnectionError("injected sender failure")
        super().send_velocity_setpoint(command)


class FlightControllerOffboardTests(unittest.TestCase):
    def setUp(self) -> None:
        base = load_flight_config()
        self.config = replace(
            base, offboard=replace(base.offboard, exit_mode="STABILIZED")
        )
        self.clock = ManualClock()

    def build(self, backend_type=ModeTransitionBackend, *, config=None, sleeper=None):
        selected_config = config or self.config
        backend = backend_type(selected_config.connection, clock=self.clock)
        controller = FlightController(
            selected_config,
            backend=backend,
            clock=self.clock,
            sleeper=sleeper or self.clock.sleep,
        )
        return controller, backend

    def connect(self, backend_type=ModeTransitionBackend, *, config=None, sleeper=None):
        controller, backend = self.build(
            backend_type, config=config, sleeper=sleeper
        )
        controller.connect()
        backend.inject_state(replace(backend.get_state(), landed=True))
        backend.clear_calls()
        return controller, backend

    def stop_sender_safely(self, controller, backend) -> None:
        backend.inject_state(
            replace(
                backend.get_state(),
                connection_state=ConnectionState.CONNECTED,
                mode="STABILIZED",
                offboard_active=False,
            )
        )
        controller.stop_offboard()

    def test_start_offboard_prestreams_zero_then_confirms_real_state(self) -> None:
        controller, backend = self.connect()
        self.addCleanup(self.stop_sender_safely, controller, backend)

        controller.start_offboard()

        self.assertTrue(controller.get_state().offboard_active)
        operations = tuple(call.operation for call in backend.calls)
        self.assertEqual(BackendOperation.VELOCITY, operations[0])
        self.assertIn(BackendOperation.SET_MODE, operations)
        first_command = backend.calls[0].payload
        self.assertIsInstance(first_command, VelocityCommand)
        self.assertTrue(first_command.is_zero)
        self.assertIn(self.config.offboard.prestream_s, self.clock.sleeps)

    def test_sender_continues_after_start_and_stops_only_after_exit(self) -> None:
        controller, backend = self.connect()
        controller.start_offboard()

        initial_count = sum(
            call.operation is BackendOperation.VELOCITY for call in backend.calls
        )
        time.sleep(0.12)
        running_count = sum(
            call.operation is BackendOperation.VELOCITY for call in backend.calls
        )
        self.assertGreater(running_count, initial_count)

        controller.stop_offboard()
        stopped_count = sum(
            call.operation is BackendOperation.VELOCITY for call in backend.calls
        )
        time.sleep(0.08)
        self.assertEqual(
            stopped_count,
            sum(call.operation is BackendOperation.VELOCITY for call in backend.calls),
        )
        self.assertFalse(controller.get_state().offboard_active)

    def test_stop_offboard_requests_configured_mode_before_sender_stops(self) -> None:
        controller, backend = self.connect()
        controller.start_offboard()

        controller.stop_offboard()

        mode_calls = [
            call for call in backend.calls if call.operation is BackendOperation.SET_MODE
        ]
        self.assertEqual("STABILIZED", mode_calls[-1].payload[0])
        self.assertFalse(controller.get_state().offboard_active)
        self.assertEqual("STABILIZED", controller.get_state().mode)

    def test_start_is_idempotent_when_offboard_and_sender_are_active(self) -> None:
        controller, backend = self.connect()
        self.addCleanup(self.stop_sender_safely, controller, backend)
        controller.start_offboard()
        mode_count = sum(
            call.operation is BackendOperation.SET_MODE for call in backend.calls
        )

        controller.start_offboard()

        self.assertEqual(
            mode_count,
            sum(call.operation is BackendOperation.SET_MODE for call in backend.calls),
        )

    def test_missing_exit_mode_refuses_without_stopping_sender(self) -> None:
        base = load_flight_config()
        missing_exit = replace(
            base, offboard=replace(base.offboard, exit_mode=None)
        )
        controller, backend = self.connect(config=missing_exit)
        controller.start_offboard()

        with self.assertRaisesRegex(OffboardExitError, "exit_mode"):
            controller.stop_offboard()

        before = len(backend.calls)
        time.sleep(0.08)
        self.assertGreater(len(backend.calls), before)
        self.assertTrue(controller.get_state().offboard_active)
        self.stop_sender_safely(controller, backend)

    def test_posctl_exit_requires_valid_fresh_3d_estimator(self) -> None:
        base = load_flight_config()
        config = replace(
            base,
            offboard=replace(base.offboard, exit_mode="POSCTL"),
            estimator=replace(base.estimator, max_status_age_s=0.5),
        )
        controller, backend = self.connect(config=config)
        controller.start_offboard()
        mode_count = sum(
            call.operation is BackendOperation.SET_MODE for call in backend.calls
        )

        with self.assertRaisesRegex(OffboardExitError, "horizontal position"):
            controller.stop_offboard()

        self.assertEqual(
            mode_count,
            sum(call.operation is BackendOperation.SET_MODE for call in backend.calls),
        )
        self.assertTrue(controller.get_state().offboard_active)
        self.stop_sender_safely(controller, backend)

    def test_posctl_exit_requires_configured_and_fresh_estimator_status(self) -> None:
        base = load_flight_config()
        valid_state = {
            "position_valid": True,
            "horizontal_velocity_valid": True,
            "vertical_position_valid": True,
            "vertical_velocity_valid": True,
        }
        for max_age_s, timestamp, expected in (
            (None, self.clock(), "configured"),
            (0.5, self.clock() - 0.51, "fresh"),
        ):
            with self.subTest(max_age_s=max_age_s, expected=expected):
                config = replace(
                    base,
                    offboard=replace(base.offboard, exit_mode="POSCTL"),
                    estimator=replace(
                        base.estimator, max_status_age_s=max_age_s
                    ),
                )
                controller, backend = self.connect(config=config)
                controller.start_offboard()
                backend.inject_state(
                    replace(
                        backend.get_state(),
                        **valid_state,
                        estimator_timestamp=timestamp,
                    )
                )

                with self.assertRaisesRegex(OffboardExitError, expected):
                    controller.stop_offboard()

                self.assertTrue(controller.get_state().offboard_active)
                self.stop_sender_safely(controller, backend)

    def test_posctl_exit_succeeds_with_valid_fresh_3d_estimator(self) -> None:
        base = load_flight_config()
        config = replace(
            base,
            offboard=replace(base.offboard, exit_mode="POSCTL"),
            estimator=replace(base.estimator, max_status_age_s=0.5),
        )
        controller, backend = self.connect(config=config)
        controller.start_offboard()
        backend.inject_state(
            replace(
                backend.get_state(),
                position_valid=True,
                horizontal_velocity_valid=True,
                vertical_position_valid=True,
                vertical_velocity_valid=True,
                estimator_timestamp=self.clock(),
            )
        )

        controller.stop_offboard()

        self.assertEqual("POSCTL", controller.get_state().mode)
        self.assertFalse(controller.get_state().offboard_active)

    def test_rejected_entry_stops_sender_and_exposes_ack_detail(self) -> None:
        controller, backend = self.connect(FakeFlightBackend)
        backend.set_command_result(
            BackendOperation.SET_MODE,
            CommandResult(CommandStatus.DENIED, "preflight rejected"),
        )

        with self.assertRaisesRegex(OffboardStartError, "preflight rejected"):
            controller.start_offboard()

        count = len(backend.calls)
        time.sleep(0.08)
        self.assertEqual(count, len(backend.calls))
        self.assertFalse(controller.get_state().offboard_active)

    def test_accepted_entry_without_state_confirmation_keeps_sender(self) -> None:
        controller, backend = self.connect(FakeFlightBackend)

        with self.assertRaisesRegex(OffboardStartError, "state confirmation"):
            controller.start_offboard(1.61)

        before = len(backend.calls)
        time.sleep(0.08)
        self.assertGreater(len(backend.calls), before)
        self.stop_sender_safely(controller, backend)

    def test_exit_rejection_keeps_sender_and_offboard_state(self) -> None:
        controller, backend = self.connect()
        controller.start_offboard()
        backend.set_command_result(
            BackendOperation.SET_MODE,
            CommandResult(CommandStatus.DENIED, "mode denied"),
        )

        with self.assertRaisesRegex(OffboardExitError, "mode denied"):
            controller.stop_offboard()

        before = len(backend.calls)
        time.sleep(0.08)
        self.assertGreater(len(backend.calls), before)
        self.assertTrue(controller.get_state().offboard_active)
        self.stop_sender_safely(controller, backend)

    def test_exit_state_timeout_keeps_sender_active(self) -> None:
        controller, backend = self.connect(EntryOnlyTransitionBackend)
        controller.start_offboard()

        with self.assertRaisesRegex(OffboardExitError, "state confirmation"):
            controller.stop_offboard(0.11)

        before = len(backend.calls)
        time.sleep(0.08)
        self.assertGreater(len(backend.calls), before)
        self.assertTrue(controller.get_state().offboard_active)
        self.stop_sender_safely(controller, backend)

    def test_link_loss_while_confirming_entry_is_explicit(self) -> None:
        controller, backend = self.connect(LinkLossOnModeRequestBackend)

        with self.assertRaisesRegex(OffboardStartError, "connection became unhealthy"):
            controller.start_offboard()

        backend.inject_state(
            replace(
                backend.get_state(),
                connection_state=ConnectionState.CONNECTED,
                mode="STABILIZED",
                offboard_active=False,
            )
        )
        controller.stop_offboard()

    def test_sender_failure_during_prestream_is_explicit(self) -> None:
        def prestream_wait(duration: float) -> None:
            self.clock.sleep(duration)
            time.sleep(0.08)

        controller, backend = self.connect(
            FailSecondSetpointBackend, sleeper=prestream_wait
        )

        with self.assertRaisesRegex(OffboardStartError, "pre-stream"):
            controller.start_offboard()

        self.assertFalse(controller.get_state().offboard_active)
        self.assertFalse(
            any(call.operation is BackendOperation.SET_MODE for call in backend.calls)
        )

    def test_start_requires_connection_and_valid_timeout(self) -> None:
        controller, backend = self.build()

        with self.assertRaises(InvalidFlightStateError):
            controller.start_offboard()

        for value in (None, True, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(InvalidCommandError):
                    controller.start_offboard(value)  # type: ignore[arg-type]
                with self.assertRaises(InvalidCommandError):
                    controller.stop_offboard(value)  # type: ignore[arg-type]

        self.assertEqual((), backend.calls)

    def test_start_timeout_must_leave_time_after_configured_prestream(self) -> None:
        controller, backend = self.build()

        with self.assertRaisesRegex(InvalidCommandError, "exceed configured prestream_s"):
            controller.start_offboard(self.config.offboard.prestream_s)

        self.assertEqual((), backend.calls)

    def test_close_stops_residual_sender_after_confirmed_non_offboard_state(self) -> None:
        controller, backend = self.connect(FakeFlightBackend)
        with self.assertRaises(OffboardStartError):
            controller.start_offboard(1.61)
        backend.inject_state(
            replace(backend.get_state(), mode="STABILIZED", offboard_active=False)
        )

        controller.close()

        count = len(backend.calls)
        time.sleep(0.08)
        self.assertEqual(count, len(backend.calls))
        self.assertFalse(backend.is_open)


if __name__ == "__main__":
    unittest.main()
