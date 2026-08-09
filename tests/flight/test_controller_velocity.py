"""F1-10 tests for the public body-relative Velocity API."""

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
from uav_tracking.flight.errors import (
    FlightControlError,
    InvalidCommandError,
    InvalidFlightStateError,
)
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

    def advance(self, duration: float) -> None:
        self.sleep(duration)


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


class FlightControllerVelocityTests(unittest.TestCase):
    def setUp(self) -> None:
        base = load_flight_config()
        self.config = replace(
            base,
            offboard=replace(
                base.offboard, send_rate_hz=100.0, exit_mode="STABILIZED"
            ),
            estimator=replace(base.estimator, max_status_age_s=0.5),
            limits=VelocityLimits(
                max_forward_m_s=1.0,
                max_right_m_s=2.0,
                max_up_m_s=0.5,
                max_down_m_s=0.4,
                max_yaw_rate_rad_s=0.3,
            ),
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
        backend.clear_calls()
        self.addCleanup(self.stop_safely, controller, backend)
        return controller, backend

    def stop_safely(self, controller, backend) -> None:
        if not backend.is_open:
            return
        backend.set_failure(BackendOperation.VELOCITY, None)
        backend.inject_state(
            replace(
                backend.get_state(),
                connection_state=ConnectionState.CONNECTED,
                mode="STABILIZED",
                offboard_active=False,
            )
        )
        controller.stop_offboard()

    def test_set_velocity_updates_sender_with_body_relative_command(self) -> None:
        controller, backend = self.connect_offboard()
        expected = VelocityCommand(0.6, -1.2, 0.3, 0.2)

        result = controller.set_velocity(
            expected.forward, expected.right, expected.up, expected.yaw_rate
        )

        self.assertIsNone(result)
        self.assertTrue(
            _wait_until(
                lambda: any(call.payload == expected for call in backend.calls)
            )
        )
        self.assertTrue(
            all(call.operation is BackendOperation.VELOCITY for call in backend.calls)
        )

    def test_each_configured_limit_accepts_exact_boundary(self) -> None:
        controller, _ = self.connect_offboard()
        commands = (
            (1.0, 0.0, 0.0, 0.0),
            (-1.0, 0.0, 0.0, 0.0),
            (0.0, 2.0, 0.0, 0.0),
            (0.0, -2.0, 0.0, 0.0),
            (0.0, 0.0, 0.5, 0.0),
            (0.0, 0.0, -0.4, 0.0),
            (0.0, 0.0, 0.0, 0.3),
            (0.0, 0.0, 0.0, -0.3),
        )

        for command in commands:
            with self.subTest(command=command):
                controller.set_velocity(*command)

    def test_exceeding_any_limit_is_rejected_without_silent_clamp(self) -> None:
        controller, backend = self.connect_offboard()
        cases = (
            ((1.01, 0.0, 0.0, 0.0), "forward"),
            ((0.0, -2.01, 0.0, 0.0), "right"),
            ((0.0, 0.0, 0.51, 0.0), "up"),
            ((0.0, 0.0, -0.41, 0.0), "down"),
            ((0.0, 0.0, 0.0, -0.31), "yaw_rate"),
        )

        for command, field in cases:
            with self.subTest(command=command):
                with self.assertRaisesRegex(InvalidCommandError, field):
                    controller.set_velocity(*command)

        time.sleep(0.03)
        self.assertTrue(
            all(
                isinstance(call.payload, VelocityCommand) and call.payload.is_zero
                for call in backend.calls
            )
        )

    def test_invalid_components_are_converted_to_public_command_error(self) -> None:
        controller, _ = self.connect_offboard()
        invalid = (None, True, "1", float("nan"), float("inf"), -float("inf"))

        for value in invalid:
            for index in range(4):
                with self.subTest(value=value, index=index):
                    command = [0.0, 0.0, 0.0, 0.0]
                    command[index] = value
                    with self.assertRaises(InvalidCommandError):
                        controller.set_velocity(*command)  # type: ignore[arg-type]

    def test_requires_healthy_connection_and_active_offboard(self) -> None:
        controller, backend = self.build()
        with self.assertRaises(InvalidFlightStateError):
            controller.set_velocity(0.0, 0.0, 0.0)

        controller.connect()
        backend.clear_calls()
        with self.assertRaisesRegex(InvalidFlightStateError, "Offboard"):
            controller.set_velocity(0.0, 0.0, 0.0)
        self.assertEqual((), backend.calls)

    def test_unconfigured_limits_reject_nonzero_but_allow_zero(self) -> None:
        base = load_flight_config()
        config = replace(
            base,
            offboard=replace(
                base.offboard, send_rate_hz=100.0, exit_mode="STABILIZED"
            ),
            limits=VelocityLimits(None, None, None, None, None),
        )
        controller, backend = self.connect_offboard(config=config)

        with self.assertRaisesRegex(InvalidCommandError, "limits"):
            controller.set_velocity(0.01, 0.0, 0.0)
        controller.set_velocity(0.0, 0.0, 0.0)

        self.assertTrue(
            _wait_until(
                lambda: any(
                    isinstance(call.payload, VelocityCommand)
                    and call.payload.is_zero
                    for call in backend.calls
                )
            )
        )

    def test_watchdog_zeros_public_velocity_after_command_timeout(self) -> None:
        controller, backend = self.connect_offboard()
        command = VelocityCommand(0.4, 0.0, 0.0)
        controller.set_velocity(command.forward, command.right, command.up)
        self.assertTrue(
            _wait_until(lambda: any(call.payload == command for call in backend.calls))
        )
        backend.clear_calls()

        self.clock.advance(self.config.offboard.command_timeout_s + 0.01)

        self.assertTrue(
            _wait_until(
                lambda: any(
                    isinstance(call.payload, VelocityCommand)
                    and call.payload.is_zero
                    for call in backend.calls
                )
            )
        )

    def test_armed_translation_requires_matching_estimator_validity(self) -> None:
        controller, backend = self.connect_offboard()
        backend.inject_state(replace(backend.get_state(), armed=True))

        with self.assertRaisesRegex(InvalidFlightStateError, "horizontal-velocity"):
            controller.set_velocity(0.1, 0.0, 0.0)
        with self.assertRaisesRegex(InvalidFlightStateError, "vertical-velocity"):
            controller.set_velocity(0.0, 0.0, 0.1)

        controller.set_velocity(0.0, 0.0, 0.0)
        controller.set_velocity(0.0, 0.0, 0.0, 0.1)

    def test_armed_translation_accepts_axis_specific_validity(self) -> None:
        controller, backend = self.connect_offboard()
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                horizontal_velocity_valid=True,
                vertical_velocity_valid=False,
                estimator_timestamp=self.clock(),
            )
        )
        controller.set_velocity(0.1, -0.1, 0.0)

        backend.inject_state(
            replace(
                backend.get_state(),
                horizontal_velocity_valid=False,
                vertical_velocity_valid=True,
                estimator_timestamp=self.clock(),
            )
        )
        controller.set_velocity(0.0, 0.0, -0.1)

    def test_armed_translation_requires_configured_fresh_estimator_status(self) -> None:
        controller, backend = self.connect_offboard()
        valid_state = replace(
            backend.get_state(),
            armed=True,
            horizontal_velocity_valid=True,
            estimator_timestamp=None,
        )
        backend.inject_state(valid_state)

        with self.assertRaisesRegex(InvalidFlightStateError, "fresh estimator"):
            controller.set_velocity(0.1, 0.0, 0.0)

        backend.inject_state(
            replace(valid_state, estimator_timestamp=self.clock() - 0.51)
        )
        with self.assertRaisesRegex(InvalidFlightStateError, "fresh estimator"):
            controller.set_velocity(0.1, 0.0, 0.0)

        no_freshness_config = replace(
            self.config,
            estimator=replace(self.config.estimator, max_status_age_s=None),
        )
        controller, backend = self.connect_offboard(config=no_freshness_config)
        backend.inject_state(
            replace(
                backend.get_state(),
                armed=True,
                horizontal_velocity_valid=True,
                estimator_timestamp=self.clock(),
            )
        )
        with self.assertRaisesRegex(InvalidFlightStateError, "configured"):
            controller.set_velocity(0.1, 0.0, 0.0)

    def test_latched_sender_failure_is_exposed_on_next_update(self) -> None:
        controller, backend = self.connect_offboard()
        backend.set_failure(
            BackendOperation.VELOCITY,
            BackendConnectionError("injected link failure"),
        )

        deadline = time.monotonic() + 0.5
        while True:
            try:
                controller.set_velocity(0.0, 0.0, 0.0)
            except FlightControlError as exc:
                self.assertIn("sender failed", str(exc))
                break
            if time.monotonic() >= deadline:
                self.fail("sender failure was not exposed by set_velocity")
            time.sleep(0.005)


def _wait_until(predicate, timeout: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


if __name__ == "__main__":
    unittest.main()
