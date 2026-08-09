"""F1-6 tests for normal ARM/DISARM ACK and state confirmation."""

from __future__ import annotations

from dataclasses import replace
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
from uav_tracking.flight.types import ConnectionState, FlightState


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def sleep(self, duration: float) -> None:
        self.now += duration


class TransitionBackend(FakeFlightBackend):
    def send_arm(self, timeout: float) -> CommandResult:
        result = super().send_arm(timeout)
        if result.acknowledged:
            self.inject_state(replace(self.get_state(), armed=True))
        return result

    def send_disarm(self, timeout: float) -> CommandResult:
        result = super().send_disarm(timeout)
        if result.acknowledged:
            self.inject_state(replace(self.get_state(), armed=False))
        return result


class LinkLossAfterArmAckBackend(FakeFlightBackend):
    def send_arm(self, timeout: float) -> CommandResult:
        result = super().send_arm(timeout)
        self.inject_state(
            replace(self.get_state(), connection_state=ConnectionState.STALE)
        )
        return result


class FlightControllerArmDisarmTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_flight_config()
        self.clock = ManualClock()

    def build(self, backend_type=TransitionBackend):
        backend = backend_type(self.config.connection, clock=self.clock)
        controller = FlightController(
            self.config,
            backend=backend,
            clock=self.clock,
            sleeper=self.clock.sleep,
        )
        return controller, backend

    def connect_landed(self, backend_type=TransitionBackend):
        controller, backend = self.build(backend_type)
        controller.connect()
        backend.inject_state(replace(backend.get_state(), landed=True))
        backend.clear_calls()
        return controller, backend

    def test_arm_waits_for_ack_and_final_armed_state(self) -> None:
        controller, backend = self.connect_landed()

        controller.arm()

        self.assertTrue(controller.get_state().armed)
        self.assertEqual(
            (BackendOperation.ARM,),
            tuple(call.operation for call in backend.calls),
        )

    def test_disarm_requires_ack_and_final_disarmed_state(self) -> None:
        controller, backend = self.connect_landed()
        backend.inject_state(replace(backend.get_state(), armed=True, landed=True))

        controller.disarm()

        self.assertFalse(controller.get_state().armed)
        self.assertEqual(BackendOperation.DISARM, backend.calls[-1].operation)

    def test_ack_accepted_without_state_transition_times_out(self) -> None:
        controller, backend = self.connect_landed(FakeFlightBackend)

        with self.assertRaisesRegex(CommandTimeoutError, "state confirmation"):
            controller.arm(0.11)

        self.assertFalse(controller.get_state().armed)
        self.assertEqual(BackendOperation.ARM, backend.calls[-1].operation)

    def test_rejected_ack_is_exposed_without_waiting_for_state(self) -> None:
        controller, backend = self.connect_landed(FakeFlightBackend)
        backend.set_command_result(
            BackendOperation.ARM,
            CommandResult(CommandStatus.DENIED, "preflight check failed"),
        )

        with self.assertRaisesRegex(CommandRejectedError, "preflight check failed"):
            controller.arm()

        self.assertEqual(100.0, self.clock.now)
        self.assertFalse(controller.get_state().armed)

    def test_backend_ack_timeout_is_exposed(self) -> None:
        controller, backend = self.connect_landed(FakeFlightBackend)
        backend.set_failure(
            BackendOperation.ARM,
            BackendTimeoutError("COMMAND_ACK missing"),
        )

        with self.assertRaisesRegex(CommandTimeoutError, "COMMAND_ACK"):
            controller.arm()

    def test_link_loss_during_state_confirmation_is_explicit(self) -> None:
        controller, _ = self.connect_landed(LinkLossAfterArmAckBackend)

        with self.assertRaisesRegex(FlightControlError, "connection became unhealthy"):
            controller.arm()

    def test_arm_requires_connection_and_rejects_airborne_state(self) -> None:
        controller, backend = self.build()
        with self.assertRaises(InvalidFlightStateError):
            controller.arm()

        controller.connect()
        backend.inject_state(replace(backend.get_state(), landed=False))
        backend.clear_calls()
        with self.assertRaisesRegex(InvalidFlightStateError, "airborne"):
            controller.arm()
        self.assertEqual((), backend.calls)

    def test_arm_is_idempotent_when_already_armed(self) -> None:
        controller, backend = self.connect_landed()
        backend.inject_state(replace(backend.get_state(), armed=True))

        controller.arm()

        self.assertEqual((), backend.calls)

    def test_disarm_is_idempotent_when_already_disarmed(self) -> None:
        controller, backend = self.connect_landed()

        controller.disarm()

        self.assertEqual((), backend.calls)

    def test_disarm_rejects_airborne_or_unknown_landed_state(self) -> None:
        for landed in (False, None):
            with self.subTest(landed=landed):
                controller, backend = self.connect_landed()
                backend.inject_state(
                    FlightState(
                        ConnectionState.CONNECTED,
                        timestamp=self.clock.now,
                        armed=True,
                        landed=landed,
                    )
                )
                backend.clear_calls()

                with self.assertRaisesRegex(InvalidFlightStateError, "landed=True"):
                    controller.disarm()

                self.assertEqual((), backend.calls)

    def test_in_progress_ack_can_complete_via_state_confirmation(self) -> None:
        controller, backend = self.connect_landed()
        backend.set_command_result(
            BackendOperation.ARM,
            CommandResult(CommandStatus.IN_PROGRESS),
        )

        controller.arm()

        self.assertTrue(controller.get_state().armed)

    def test_public_timeout_validation_happens_before_backend_command(self) -> None:
        controller, backend = self.connect_landed()

        for value in (None, True, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(InvalidCommandError):
                    controller.arm(value)  # type: ignore[arg-type]
                with self.assertRaises(InvalidCommandError):
                    controller.disarm(value)  # type: ignore[arg-type]

        self.assertEqual((), backend.calls)


if __name__ == "__main__":
    unittest.main()
