"""Thread-safe desired-command sender used by the Offboard lifecycle."""

from __future__ import annotations

from collections.abc import Callable
import math
from numbers import Real
from threading import Condition, Event, RLock, Thread, current_thread
import time

from .backend import BackendError, FlightBackend
from .types import VelocityCommand


class OffboardSenderError(Exception):
    """The internal sender could not start, continue, or stop cleanly."""


class OffboardSender:
    """Send the latest immutable command at a configured rate on one worker."""

    def __init__(
        self,
        backend: FlightBackend,
        send_rate_hz: float,
        command_timeout_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not isinstance(backend, FlightBackend):
            raise TypeError("backend must implement FlightBackend")
        if not callable(clock):
            raise TypeError("clock must be callable")
        self._backend = backend
        self._send_rate_hz = _positive_rate(send_rate_hz)
        self._command_timeout_s = _positive_duration(
            command_timeout_s, "command_timeout_s"
        )
        self._clock = clock
        self._lock = RLock()
        self._condition = Condition(self._lock)
        self._desired_command = VelocityCommand.zero()
        self._desired_updated_at = self._now()
        self._desired_revision = 0
        self._last_sent_command: VelocityCommand | None = None
        self._last_sent_at: float | None = None
        self._last_sent_revision: int | None = None
        self._stop_event: Event | None = None
        self._thread: Thread | None = None
        self._error: OffboardSenderError | None = None

    @property
    def send_rate_hz(self) -> float:
        """Return the validated configured send rate."""

        return self._send_rate_hz

    @property
    def command_timeout_s(self) -> float:
        """Return the validated watchdog timeout."""

        return self._command_timeout_s

    @property
    def desired_command(self) -> VelocityCommand:
        """Return the latest immutable desired-command snapshot."""

        with self._lock:
            return self._desired_command

    @property
    def last_sent_command(self) -> VelocityCommand | None:
        """Return the last command confirmed written by the backend."""

        with self._lock:
            return self._last_sent_command

    @property
    def last_sent_at(self) -> float | None:
        """Return the clock time of the last successful backend write."""

        with self._lock:
            return self._last_sent_at

    @property
    def last_sent_revision(self) -> int | None:
        """Return the newest desired-command revision successfully written."""

        with self._lock:
            return self._last_sent_revision

    @property
    def is_running(self) -> bool:
        """Whether the worker is alive and has not latched an error."""

        with self._lock:
            return (
                self._thread is not None
                and self._thread.is_alive()
                and self._error is None
            )

    def start(self, initial_command: VelocityCommand | None = None) -> None:
        """Send once synchronously, then start the independent worker."""

        command = VelocityCommand.zero() if initial_command is None else initial_command
        _require_command(command)
        updated_at = self._now()
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = None
            self._stop_event = None
            self._error = None
            self._desired_command = command
            self._desired_updated_at = updated_at
            self._desired_revision += 1
            revision = self._desired_revision
            self._last_sent_command = None
            self._last_sent_at = None
            self._last_sent_revision = None

        try:
            self._backend.send_velocity_setpoint(command)
        except BackendError as exc:
            raise OffboardSenderError("unable to send initial Offboard setpoint") from exc
        sent_at = self._now()
        with self._lock:
            self._last_sent_command = command
            self._last_sent_at = sent_at
            self._last_sent_revision = revision
            self._condition.notify_all()

        stop_event = Event()
        thread = Thread(
            target=self._run,
            args=(stop_event,),
            name="flight-offboard-sender",
            daemon=True,
        )
        with self._lock:
            self._stop_event = stop_event
            self._thread = thread
        thread.start()

    def update(self, command: VelocityCommand) -> int:
        """Atomically replace the command used by future sender iterations."""

        _require_command(command)
        updated_at = self._now()
        with self._lock:
            if self._error is not None:
                raise OffboardSenderError("Offboard sender has failed") from self._error
            self._desired_command = command
            self._desired_updated_at = updated_at
            self._desired_revision += 1
            return self._desired_revision

    def wait_until_sent(self, revision: int, timeout_s: float) -> None:
        """Wait until ``revision`` or a newer command is successfully written."""

        if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 0:
            raise ValueError("revision must be a positive integer")
        timeout = _positive_duration(timeout_s, "timeout_s")
        with self._condition:
            completed = self._condition.wait_for(
                lambda: (
                    (
                        self._last_sent_revision is not None
                        and self._last_sent_revision >= revision
                    )
                    or self._error is not None
                    or self._thread is None
                    or not self._thread.is_alive()
                ),
                timeout=timeout,
            )
            if (
                self._last_sent_revision is not None
                and self._last_sent_revision >= revision
            ):
                return
            if self._error is not None:
                raise OffboardSenderError(
                    f"sender failed before command revision {revision} was delivered"
                ) from self._error
            if not completed:
                raise OffboardSenderError(
                    f"timed out waiting for command revision {revision} delivery"
                )
            raise OffboardSenderError(
                f"sender stopped before command revision {revision} was delivered"
            )

    def require_healthy(self) -> None:
        """Raise when the worker failed or is not running."""

        with self._lock:
            thread = self._thread
            error = self._error
        if error is not None:
            raise OffboardSenderError("Offboard sender failed") from error
        if thread is None or not thread.is_alive():
            raise OffboardSenderError("Offboard sender is not running")

    def stop(self) -> None:
        """Stop and join the worker without sending any implicit command."""

        with self._lock:
            stop_event = self._stop_event
            thread = self._thread
        if stop_event is None or thread is None:
            return

        stop_event.set()
        if thread is not current_thread():
            thread.join(timeout=max(1.0, 2.0 / self._send_rate_hz))
        if thread.is_alive():
            raise OffboardSenderError("Offboard sender worker did not stop")

        with self._lock:
            if self._thread is thread:
                self._thread = None
                self._stop_event = None
                self._error = None
                self._condition.notify_all()

    def _run(self, stop_event: Event) -> None:
        period_s = 1.0 / self._send_rate_hz
        while not stop_event.wait(period_s):
            try:
                now = self._now()
                command, revision = self._command_for_send(now)
                self._backend.send_velocity_setpoint(command)
                sent_at = self._now()
            except (BackendError, OffboardSenderError) as exc:
                error = OffboardSenderError("unable to send Offboard setpoint")
                error.__cause__ = exc
                with self._lock:
                    self._error = error
                    self._condition.notify_all()
                stop_event.set()
                return
            with self._lock:
                self._last_sent_command = command
                self._last_sent_at = sent_at
                self._last_sent_revision = revision
                self._condition.notify_all()

    def _command_for_send(self, now: float) -> tuple[VelocityCommand, int]:
        with self._lock:
            if now < self._desired_updated_at:
                raise OffboardSenderError(
                    "sender clock moved backwards after a command update"
                )
            if (
                not self._desired_command.is_zero
                and now - self._desired_updated_at > self._command_timeout_s
            ):
                self._desired_command = VelocityCommand.zero()
                self._desired_updated_at = now
                self._desired_revision += 1
            return self._desired_command, self._desired_revision

    def _now(self) -> float:
        value = self._clock()
        if isinstance(value, bool) or not isinstance(value, Real):
            raise OffboardSenderError("sender clock must return a real number")
        converted = float(value)
        if not math.isfinite(converted) or converted < 0.0:
            raise OffboardSenderError(
                "sender clock must return a finite non-negative value"
            )
        return converted


def _require_command(command: object) -> VelocityCommand:
    if not isinstance(command, VelocityCommand):
        raise TypeError("command must be a VelocityCommand")
    return command


def _positive_rate(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError("send_rate_hz must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 2.0:
        raise ValueError("send_rate_hz must be finite and greater than 2 Hz")
    return converted


def _positive_duration(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{field} must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise ValueError(f"{field} must be finite and greater than zero")
    return converted
