"""F1-8 tests for the independent desired-command Offboard sender."""

from __future__ import annotations

from threading import Lock, Thread
import time
import unittest

from uav_tracking.flight.backend import (
    BackendConnectionError,
    BackendOperation,
)
from uav_tracking.flight.config import load_flight_config
from uav_tracking.flight.fake_backend import FakeFlightBackend
from uav_tracking.flight.offboard_sender import OffboardSender, OffboardSenderError
from uav_tracking.flight.types import VelocityCommand


class FailAfterInitialSetpointBackend(FakeFlightBackend):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._setpoint_count = 0

    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        self._setpoint_count += 1
        if self._setpoint_count >= 2:
            raise BackendConnectionError("injected asynchronous write failure")
        super().send_velocity_setpoint(command)


class RejectWatchdogZeroBackend(FakeFlightBackend):
    def send_velocity_setpoint(self, command: VelocityCommand) -> None:
        if command.is_zero:
            raise BackendConnectionError("injected watchdog zero write failure")
        super().send_velocity_setpoint(command)


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self._now = now
        self._lock = Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, duration: float) -> None:
        with self._lock:
            self._now += duration


class OffboardSenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_flight_config()
        self.backend = FakeFlightBackend(self.config.connection)
        self.backend.connect(1.0)
        self.backend.clear_calls()

    def build(
        self,
        rate: float = 100.0,
        backend=None,
        timeout: float = 0.5,
        clock=None,
    ) -> OffboardSender:
        kwargs = {} if clock is None else {"clock": clock}
        return OffboardSender(backend or self.backend, rate, timeout, **kwargs)

    def test_construction_is_configured_and_has_no_io(self) -> None:
        sender = self.build(37.5)

        self.assertEqual(37.5, sender.send_rate_hz)
        self.assertEqual(0.5, sender.command_timeout_s)
        self.assertEqual(VelocityCommand.zero(), sender.desired_command)
        self.assertFalse(sender.is_running)
        self.assertEqual((), self.backend.calls)

    def test_start_sends_initial_command_and_runs_without_caller_updates(self) -> None:
        sender = self.build()
        command = VelocityCommand(0.2, -0.1, 0.0, 0.05)
        self.addCleanup(sender.stop)

        sender.start(command)
        self.assertTrue(sender.is_running)
        self.assertEqual(command, self.backend.calls[0].payload)
        self.assertTrue(_wait_until(lambda: len(self.backend.calls) >= 3))

    def test_update_atomically_changes_future_sender_payload(self) -> None:
        sender = self.build()
        self.addCleanup(sender.stop)
        sender.start()
        command = VelocityCommand(0.4, 0.3, -0.2, -0.1)

        sender.update(command)

        self.assertEqual(command, sender.desired_command)
        self.assertTrue(
            _wait_until(
                lambda: any(call.payload == command for call in self.backend.calls)
            )
        )

    def test_concurrent_updates_preserve_complete_immutable_commands(self) -> None:
        sender = self.build(200.0)
        self.addCleanup(sender.stop)
        sender.start()
        commands = [
            VelocityCommand(index / 10.0, -index / 20.0, 0.0, index / 100.0)
            for index in range(1, 9)
        ]
        errors: list[Exception] = []

        def update_many(command: VelocityCommand) -> None:
            try:
                for _ in range(100):
                    sender.update(command)
            except Exception as exc:  # pragma: no cover - assertion captures it
                errors.append(exc)

        workers = [Thread(target=update_many, args=(command,)) for command in commands]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()

        self.assertEqual([], errors)
        self.assertIn(sender.desired_command, commands)
        self.assertTrue(
            all(
                isinstance(call.payload, VelocityCommand)
                for call in self.backend.calls
                if call.operation is BackendOperation.VELOCITY
            )
        )

    def test_start_is_idempotent_while_worker_is_running(self) -> None:
        sender = self.build()
        self.addCleanup(sender.stop)
        initial = VelocityCommand(0.1, 0.0, 0.0)
        sender.start(initial)

        sender.start(VelocityCommand(0.9, 0.0, 0.0))

        self.assertTrue(sender.is_running)
        self.assertEqual(initial, sender.desired_command)

    def test_stop_is_idempotent_and_ends_periodic_sends(self) -> None:
        sender = self.build()
        sender.start()
        self.assertTrue(_wait_until(lambda: len(self.backend.calls) >= 2))

        sender.stop()
        sender.stop()

        count = len(self.backend.calls)
        time.sleep(0.04)
        self.assertEqual(count, len(self.backend.calls))
        self.assertFalse(sender.is_running)

    def test_configured_rate_changes_send_cadence(self) -> None:
        slow_backend = FakeFlightBackend(self.config.connection)
        fast_backend = FakeFlightBackend(self.config.connection)
        slow_backend.connect(1.0)
        fast_backend.connect(1.0)
        slow_backend.clear_calls()
        fast_backend.clear_calls()
        slow = self.build(10.0, slow_backend)
        fast = self.build(100.0, fast_backend)
        self.addCleanup(slow.stop)
        self.addCleanup(fast.stop)

        slow.start()
        fast.start()
        time.sleep(0.13)

        self.assertGreater(len(fast_backend.calls), len(slow_backend.calls) + 4)

    def test_initial_send_failure_is_immediately_reported(self) -> None:
        self.backend.set_failure(
            BackendOperation.VELOCITY,
            BackendConnectionError("initial write failed"),
        )
        sender = self.build()

        with self.assertRaisesRegex(OffboardSenderError, "initial"):
            sender.start()

        self.assertFalse(sender.is_running)

    def test_asynchronous_failure_is_latched_and_reported(self) -> None:
        backend = FailAfterInitialSetpointBackend(self.config.connection)
        backend.connect(1.0)
        backend.clear_calls()
        sender = self.build(100.0, backend)
        self.addCleanup(sender.stop)
        sender.start()
        self.assertTrue(_wait_until(lambda: not sender.is_running))

        with self.assertRaisesRegex(OffboardSenderError, "failed"):
            sender.require_healthy()
        with self.assertRaisesRegex(OffboardSenderError, "failed"):
            sender.update(VelocityCommand.zero())

    def test_watchdog_zeros_stale_nonzero_command_and_sender_continues(self) -> None:
        clock = ManualClock()
        command = VelocityCommand(0.4, -0.2, 0.1, 0.05)
        sender = self.build(200.0, timeout=0.5, clock=clock)
        self.addCleanup(sender.stop)
        sender.start(command)

        clock.advance(0.51)

        self.assertTrue(
            _wait_until(lambda: sender.last_sent_command == VelocityCommand.zero())
        )
        self.assertEqual(VelocityCommand.zero(), sender.desired_command)
        self.assertTrue(sender.is_running)
        count = len(self.backend.calls)
        time.sleep(0.03)
        self.assertGreater(len(self.backend.calls), count)
        self.assertTrue(
            all(call.operation is BackendOperation.VELOCITY for call in self.backend.calls)
        )

    def test_command_refresh_restarts_watchdog_deadline(self) -> None:
        clock = ManualClock()
        command = VelocityCommand(0.3, 0.0, 0.0)
        sender = self.build(200.0, timeout=0.5, clock=clock)
        self.addCleanup(sender.stop)
        sender.start(command)
        clock.advance(0.4)

        sender.update(command)
        clock.advance(0.4)
        time.sleep(0.03)

        self.assertEqual(command, sender.desired_command)
        self.assertEqual(command, sender.last_sent_command)
        self.assertTrue(sender.is_running)

    def test_zero_command_remains_zero_without_stopping_sender(self) -> None:
        clock = ManualClock()
        sender = self.build(200.0, timeout=0.5, clock=clock)
        self.addCleanup(sender.stop)
        sender.start()
        clock.advance(10.0)

        self.assertTrue(_wait_until(lambda: len(self.backend.calls) >= 3))
        self.assertEqual(VelocityCommand.zero(), sender.desired_command)
        self.assertEqual(VelocityCommand.zero(), sender.last_sent_command)
        self.assertTrue(sender.is_running)

    def test_failed_watchdog_zero_is_not_recorded_as_successfully_sent(self) -> None:
        clock = ManualClock()
        backend = RejectWatchdogZeroBackend(self.config.connection)
        backend.connect(1.0)
        backend.clear_calls()
        command = VelocityCommand(0.2, 0.0, 0.0)
        sender = self.build(200.0, backend, timeout=0.5, clock=clock)
        self.addCleanup(sender.stop)
        sender.start(command)
        self.assertEqual(command, sender.last_sent_command)

        clock.advance(0.51)

        self.assertTrue(_wait_until(lambda: not sender.is_running))
        self.assertEqual(VelocityCommand.zero(), sender.desired_command)
        self.assertEqual(command, sender.last_sent_command)
        with self.assertRaises(OffboardSenderError):
            sender.require_healthy()

    def test_rate_and_command_validation_rejects_invalid_values(self) -> None:
        for value in (
            None,
            True,
            0.0,
            2.0,
            -1.0,
            float("nan"),
            float("inf"),
        ):
            with self.subTest(rate=value):
                with self.assertRaises((TypeError, ValueError)):
                    OffboardSender(self.backend, value, 0.5)  # type: ignore[arg-type]

        for value in (None, True, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(timeout=value):
                with self.assertRaises((TypeError, ValueError)):
                    OffboardSender(
                        self.backend, 20.0, value  # type: ignore[arg-type]
                    )

        sender = self.build()
        with self.assertRaises(TypeError):
            sender.start(object())  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            sender.update(object())  # type: ignore[arg-type]


def _wait_until(predicate, timeout: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


if __name__ == "__main__":
    unittest.main()
