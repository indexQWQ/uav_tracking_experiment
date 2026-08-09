"""F1-4 mock tests for the lazy pymavlink backend."""

from __future__ import annotations

from dataclasses import replace
import math
import unittest
from unittest.mock import patch

from uav_tracking.flight.backend import (
    BackendCommandError,
    BackendConnectionError,
    BackendTimeoutError,
    CommandStatus,
    FlightBackend,
)
from uav_tracking.flight.config import ConnectionConfig
from uav_tracking.flight.mavlink_backend import (
    PymavlinkBackend,
    _install_pymavlink_instance_cache_guard,
)
from uav_tracking.flight.types import ConnectionState, VelocityCommand


class ManualClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class Message:
    def __init__(self, message_type: str, *, system_id: int = 1, component_id: int = 1, **fields):
        self._message_type = message_type
        self._system_id = system_id
        self._component_id = component_id
        for name, value in fields.items():
            setattr(self, name, value)

    def get_type(self) -> str:
        return self._message_type

    def get_srcSystem(self) -> int:
        return self._system_id

    def get_srcComponent(self) -> int:
        return self._component_id


class MavlinkConstants:
    MAV_MODE_FLAG_SAFETY_ARMED = 128
    MAV_CMD_COMPONENT_ARM_DISARM = 400
    MAV_CMD_DO_SET_MODE = 176
    MAV_CMD_NAV_TAKEOFF = 22
    MAV_CMD_NAV_LAND = 21
    MAV_FRAME_BODY_NED = 8

    MAV_RESULT_ACCEPTED = 0
    MAV_RESULT_TEMPORARILY_REJECTED = 1
    MAV_RESULT_DENIED = 2
    MAV_RESULT_UNSUPPORTED = 3
    MAV_RESULT_FAILED = 4
    MAV_RESULT_IN_PROGRESS = 5
    MAV_RESULT_CANCELLED = 6

    ESTIMATOR_VELOCITY_HORIZ = 2
    ESTIMATOR_VELOCITY_VERT = 4
    ESTIMATOR_POS_HORIZ_REL = 8
    ESTIMATOR_POS_HORIZ_ABS = 16
    ESTIMATOR_POS_VERT_ABS = 32
    ESTIMATOR_POS_VERT_AGL = 64

    MAV_LANDED_STATE_UNDEFINED = 0
    MAV_LANDED_STATE_ON_GROUND = 1
    MAV_LANDED_STATE_IN_AIR = 2
    MAV_LANDED_STATE_TAKEOFF = 3
    MAV_LANDED_STATE_LANDING = 4


class Sender:
    def __init__(self) -> None:
        self.command_long_calls: list[tuple[object, ...]] = []
        self.velocity_calls: list[tuple[object, ...]] = []
        self.error: Exception | None = None

    def command_long_send(self, *args) -> None:
        if self.error is not None:
            raise self.error
        self.command_long_calls.append(args)

    def set_position_target_local_ned_send(self, *args) -> None:
        if self.error is not None:
            raise self.error
        self.velocity_calls.append(args)


class Connection:
    def __init__(self, messages: list[Message] | None = None) -> None:
        self.messages = list(messages or [])
        self.mav = Sender()
        self.target_system = 0
        self.target_component = 0
        self.close_count = 0
        self.mode_requests: list[str] = []
        self.receive_error: Exception | None = None
        self.mode_error: Exception | None = None
        self.portdead = False

    def recv_match(self, *, blocking: bool, timeout: float | None = None):
        if self.receive_error is not None:
            raise self.receive_error
        return self.messages.pop(0) if self.messages else None

    def close(self) -> None:
        self.close_count += 1

    def mode_mapping(self):
        return {"OFFBOARD": (1, 6, 0), "STABILIZED": (1, 7, 0)}

    def set_mode(self, mode: str) -> None:
        if self.mode_error is not None:
            raise self.mode_error
        self.mode_requests.append(mode)


class MavutilModule:
    mavlink = MavlinkConstants
    px4_map = {"OFFBOARD": (1, 6, 0), "STABILIZED": (1, 7, 0)}

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.connection_calls: list[tuple[str, int, bool]] = []

    def mavlink_connection(self, device: str, *, baud: int, autoreconnect: bool):
        self.connection_calls.append((device, baud, autoreconnect))
        return self.connection


def heartbeat(
    *, system_id: int = 1, component_id: int = 1, armed: bool = False, main_mode: int = 0
) -> Message:
    return Message(
        "HEARTBEAT",
        system_id=system_id,
        component_id=component_id,
        base_mode=MavlinkConstants.MAV_MODE_FLAG_SAFETY_ARMED if armed else 0,
        custom_mode=main_mode << 16,
    )


def ack(command: int, result: int, *, system_id: int = 1, component_id: int = 1) -> Message:
    return Message(
        "COMMAND_ACK",
        system_id=system_id,
        component_id=component_id,
        command=command,
        result=result,
        result_param2=0,
    )


class PymavlinkBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = ManualClock()
        self.config = ConnectionConfig(
            device="/dev/fake-pixhawk",
            baud=921600,
            system_id=1,
            component_id=1,
            heartbeat_timeout_s=3.0,
        )

    def build(self, messages: list[Message] | None = None):
        connection = Connection(messages)
        module = MavutilModule(connection)
        backend = PymavlinkBackend(self.config, clock=self.clock, mavutil_module=module)
        return backend, connection, module

    def connect(self, extra_messages: list[Message] | None = None):
        backend, connection, module = self.build([heartbeat(), *(extra_messages or [])])
        backend.connect(10.0)
        return backend, connection, module

    def test_is_lazy_and_satisfies_backend_contract(self) -> None:
        backend, _, _ = self.build()

        self.assertIsInstance(backend, FlightBackend)
        self.assertFalse(backend.is_open)
        self.assertEqual(ConnectionState.DISCONNECTED, backend.get_state().connection_state)

    def test_missing_pymavlink_is_reported_only_when_connecting(self) -> None:
        backend = PymavlinkBackend(self.config, clock=self.clock)

        with patch("uav_tracking.flight.mavlink_backend.importlib.import_module", side_effect=ImportError):
            with self.assertRaisesRegex(BackendConnectionError, "flight extra"):
                backend.connect(10.0)
        self.assertFalse(backend.is_open)
        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

    def test_connect_filters_target_heartbeat_and_sets_target_ids(self) -> None:
        backend, connection, module = self.build(
            [heartbeat(system_id=2), heartbeat(component_id=2), heartbeat()]
        )

        backend.connect(10.0)

        self.assertTrue(backend.is_open)
        self.assertTrue(backend.get_state().connected)
        self.assertEqual(1, connection.target_system)
        self.assertEqual(1, connection.target_component)
        self.assertEqual([("/dev/fake-pixhawk", 921600, False)], module.connection_calls)

    def test_connect_forwards_router_tcp_endpoint_unchanged(self) -> None:
        connection = Connection([heartbeat()])
        module = MavutilModule(connection)
        config = replace(self.config, device="tcp:127.0.0.1:5760")
        backend = PymavlinkBackend(config, clock=self.clock, mavutil_module=module)

        backend.connect(10.0)

        self.assertEqual(
            [("tcp:127.0.0.1:5760", 921600, False)],
            module.connection_calls,
        )

    def test_connect_timeout_closes_partial_connection(self) -> None:
        backend, connection, _ = self.build([])

        with self.assertRaises(BackendTimeoutError):
            backend.connect(10.0)

        self.assertFalse(backend.is_open)
        self.assertEqual(1, connection.close_count)
        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

    def test_normal_arm_uses_zero_force_and_ack_does_not_change_state(self) -> None:
        backend, connection, _ = self.connect(
            [ack(MavlinkConstants.MAV_CMD_COMPONENT_ARM_DISARM, MavlinkConstants.MAV_RESULT_ACCEPTED)]
        )

        result = backend.send_arm(8.0)

        sent = connection.mav.command_long_calls[-1]
        self.assertEqual((1, 1, 400, 0), sent[:4])
        self.assertEqual(1.0, sent[4])
        self.assertEqual(0.0, sent[5])
        self.assertTrue(result.accepted)
        self.assertFalse(backend.get_state().armed)

    def test_disarm_and_rejected_ack_are_normalized(self) -> None:
        backend, connection, _ = self.connect(
            [ack(MavlinkConstants.MAV_CMD_COMPONENT_ARM_DISARM, MavlinkConstants.MAV_RESULT_DENIED)]
        )

        result = backend.send_disarm(8.0)

        self.assertEqual(0.0, connection.mav.command_long_calls[-1][4])
        self.assertEqual(CommandStatus.DENIED, result.status)
        self.assertIn("result=2", result.detail or "")

    def test_ack_decode_supports_legacy_dialect_without_cancelled_result(self) -> None:
        connection = Connection(
            [
                heartbeat(),
                ack(
                    MavlinkConstants.MAV_CMD_COMPONENT_ARM_DISARM,
                    MavlinkConstants.MAV_RESULT_ACCEPTED,
                ),
            ]
        )
        module = MavutilModule(connection)
        module.mavlink = type(
            "LegacyMavlinkConstants",
            (),
            {
                name: value
                for name, value in vars(MavlinkConstants).items()
                if not name.startswith("__") and name != "MAV_RESULT_CANCELLED"
            },
        )
        backend = PymavlinkBackend(
            self.config,
            clock=self.clock,
            mavutil_module=module,
        )
        backend.connect(10.0)

        result = backend.send_arm(8.0)

        self.assertEqual(CommandStatus.ACCEPTED, result.status)

    def test_legacy_instance_cache_is_initialized_before_posting(self) -> None:
        class CachedMessage:
            _instance_field = "id"
            _instances = None
            id = None

        cached_message = CachedMessage()
        system_state = type(
            "SystemState",
            (),
            {"messages": {"BATTERY_STATUS": cached_message}},
        )()
        observations: list[object] = []
        connection = type(
            "LegacyCachingConnection",
            (),
            {
                "sysid_state": {1: system_state},
                "post_message": lambda self, message: observations.append(
                    cached_message._instances
                ),
            },
        )()
        incoming = Message("BATTERY_STATUS", id=0)
        incoming._instance_field = "id"

        _install_pymavlink_instance_cache_guard(connection)
        connection.post_message(incoming)

        self.assertEqual({}, cached_message._instances)
        self.assertEqual([{}], observations)

    def test_ack_wait_filters_source_and_command_while_updating_state(self) -> None:
        backend, _, _ = self.connect(
            [
                ack(999, MavlinkConstants.MAV_RESULT_ACCEPTED),
                ack(400, MavlinkConstants.MAV_RESULT_ACCEPTED, system_id=2),
                heartbeat(armed=True),
                ack(400, MavlinkConstants.MAV_RESULT_ACCEPTED),
            ]
        )

        result = backend.send_arm(8.0)

        self.assertTrue(result.accepted)
        self.assertTrue(backend.get_state().armed)

    def test_mode_request_validates_mapping_and_waits_for_ack(self) -> None:
        backend, connection, _ = self.connect(
            [ack(MavlinkConstants.MAV_CMD_DO_SET_MODE, MavlinkConstants.MAV_RESULT_ACCEPTED)]
        )

        result = backend.request_mode("offboard", 5.0)

        self.assertTrue(result.accepted)
        self.assertEqual(["OFFBOARD"], connection.mode_requests)
        with self.assertRaises(BackendCommandError):
            backend.request_mode("not-a-px4-mode", 5.0)

    def test_velocity_mapping_uses_body_ned_and_up_to_negative_down(self) -> None:
        backend, connection, _ = self.connect()
        command = VelocityCommand(1.2, -0.4, 0.3, 0.25)

        backend.send_velocity_setpoint(command)

        sent = connection.mav.velocity_calls[-1]
        self.assertEqual(100000, sent[0])
        self.assertEqual((1, 1, 8, 1479), sent[1:5])
        self.assertEqual((0.0, 0.0, 0.0), sent[5:8])
        self.assertEqual((1.2, -0.4, -0.3), sent[8:11])
        self.assertEqual((0.0, 0.0, 0.0), sent[11:14])
        self.assertEqual(0.0, sent[14])
        self.assertEqual(0.25, sent[15])

    def test_telemetry_is_normalized_without_treating_gps_as_estimator_validity(self) -> None:
        backend, connection, _ = self.connect()
        connection.messages.extend(
            [
                heartbeat(armed=True, main_mode=6),
                Message("ATTITUDE", roll=math.pi / 2, pitch=0.0, yaw=-math.pi / 4),
                Message(
                    "SYS_STATUS",
                    voltage_battery=15363,
                    current_battery=76,
                    battery_remaining=82,
                ),
                Message("GPS_RAW_INT", fix_type=3, satellites_visible=12),
                Message("LOCAL_POSITION_NED", x=1.0, y=-2.0, z=-3.25, vx=0.1, vy=0.2, vz=-0.3),
                Message("EXTENDED_SYS_STATE", landed_state=1),
            ]
        )

        before_estimator = backend.get_state()

        self.assertEqual("OFFBOARD", before_estimator.mode)
        self.assertTrue(before_estimator.offboard_active)
        self.assertTrue(before_estimator.armed)
        self.assertAlmostEqual(90.0, before_estimator.roll_deg or 0.0)
        self.assertAlmostEqual(-45.0, before_estimator.yaw_deg or 0.0)
        self.assertAlmostEqual(15.363, before_estimator.battery_voltage or 0.0)
        self.assertAlmostEqual(0.76, before_estimator.battery_current_a or 0.0)
        self.assertEqual(82.0, before_estimator.battery_remaining)
        self.assertEqual(100.0, before_estimator.battery_timestamp)
        self.assertTrue(before_estimator.is_battery_fresh(0.0, now=100.0))
        self.assertEqual(3, before_estimator.gps_fix_type)
        self.assertEqual(12, before_estimator.satellites_visible)
        self.assertAlmostEqual(1.0, before_estimator.local_position_north_m or 0.0)
        self.assertAlmostEqual(-2.0, before_estimator.local_position_east_m or 0.0)
        self.assertAlmostEqual(3.25, before_estimator.relative_altitude_m or 0.0)
        self.assertAlmostEqual(0.1, before_estimator.local_velocity_north_m_s or 0.0)
        self.assertAlmostEqual(0.2, before_estimator.local_velocity_east_m_s or 0.0)
        self.assertAlmostEqual(-0.3, before_estimator.local_velocity_down_m_s or 0.0)
        self.assertFalse(before_estimator.position_valid)
        self.assertFalse(before_estimator.velocity_valid)
        self.assertFalse(before_estimator.horizontal_velocity_valid)
        self.assertFalse(before_estimator.vertical_velocity_valid)
        self.assertFalse(before_estimator.vertical_position_valid)
        self.assertTrue(before_estimator.landed)

        connection.messages.append(Message("ESTIMATOR_STATUS", flags=2 | 4 | 8 | 32))
        estimated = backend.get_state()
        self.assertTrue(estimated.position_valid)
        self.assertTrue(estimated.velocity_valid)
        self.assertTrue(estimated.horizontal_velocity_valid)
        self.assertTrue(estimated.vertical_velocity_valid)
        self.assertTrue(estimated.vertical_position_valid)

    def test_unknown_battery_values_remain_unavailable(self) -> None:
        backend, connection, _ = self.connect()
        connection.messages.append(
            Message(
                "SYS_STATUS",
                voltage_battery=65535,
                current_battery=-1,
                battery_remaining=-1,
            )
        )

        state = backend.get_state()

        self.assertIsNone(state.battery_voltage)
        self.assertIsNone(state.battery_current_a)
        self.assertIsNone(state.battery_remaining)
        self.assertEqual(100.0, state.battery_timestamp)

    def test_non_finite_local_position_altitude_remains_unavailable(self) -> None:
        backend, connection, _ = self.connect()
        connection.messages.append(
            Message(
                "LOCAL_POSITION_NED",
                x=math.nan,
                y=math.inf,
                z=math.nan,
                vx=-math.inf,
                vy=math.nan,
                vz=math.inf,
            )
        )

        state = backend.get_state()

        self.assertIsNone(state.local_position_north_m)
        self.assertIsNone(state.local_position_east_m)
        self.assertIsNone(state.relative_altitude_m)
        self.assertIsNone(state.local_velocity_north_m_s)
        self.assertIsNone(state.local_velocity_east_m_s)
        self.assertIsNone(state.local_velocity_down_m_s)

    def test_stale_heartbeat_blocks_commands(self) -> None:
        backend, _, _ = self.connect()
        self.clock.now = 104.0

        state = backend.get_state()

        self.assertEqual(ConnectionState.STALE, state.connection_state)
        with self.assertRaises(BackendConnectionError):
            backend.send_velocity_setpoint(VelocityCommand.zero())

    def test_write_failure_marks_connection_error(self) -> None:
        backend, connection, _ = self.connect()
        connection.mav.error = OSError("serial write failed")

        with self.assertRaises(BackendConnectionError):
            backend.send_velocity_setpoint(VelocityCommand.zero())

        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

        connection.messages.append(heartbeat())
        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

    def test_silent_mavserial_portdead_failure_is_exposed(self) -> None:
        backend, connection, _ = self.connect()

        def silently_fail_write(*args) -> None:
            connection.portdead = True

        connection.mav.set_position_target_local_ned_send = silently_fail_write

        with self.assertRaisesRegex(BackendConnectionError, "velocity setpoint"):
            backend.send_velocity_setpoint(VelocityCommand.zero())

        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)
        with self.assertRaisesRegex(BackendConnectionError, "marked dead"):
            backend.send_velocity_setpoint(VelocityCommand.zero())

    def test_silent_mavserial_portdead_mode_failure_is_exposed(self) -> None:
        backend, connection, _ = self.connect()

        def silently_fail_mode(mode: str) -> None:
            connection.portdead = True

        connection.set_mode = silently_fail_mode

        with self.assertRaisesRegex(BackendConnectionError, "mode request"):
            backend.request_mode("STABILIZED", 5.0)

        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

    def test_silent_mavserial_portdead_command_failure_is_exposed(self) -> None:
        backend, connection, _ = self.connect()

        def silently_fail_command(*args) -> None:
            connection.portdead = True

        connection.mav.command_long_send = silently_fail_command

        with self.assertRaisesRegex(BackendConnectionError, "MAVLink command 400"):
            backend.send_arm(5.0)

        self.assertEqual(ConnectionState.ERROR, backend.get_state().connection_state)

    def test_get_state_reaches_heartbeat_after_high_rate_backlog(self) -> None:
        backend, connection, _ = self.connect()
        self.clock.now += 4.0
        connection.messages.extend(
            [
                Message(
                    "ATTITUDE",
                    roll=0.0,
                    pitch=0.0,
                    yaw=0.0,
                )
                for _ in range(1_200)
            ]
        )
        connection.messages.append(heartbeat())

        state = backend.get_state()

        self.assertEqual(ConnectionState.CONNECTED, state.connection_state)

    def test_unverified_takeoff_is_blocked_while_land_uses_normal_command(self) -> None:
        backend, connection, _ = self.connect(
            [
                ack(MavlinkConstants.MAV_CMD_NAV_LAND, MavlinkConstants.MAV_RESULT_ACCEPTED),
            ]
        )

        with self.assertRaisesRegex(BackendCommandError, "relative-height"):
            backend.send_takeoff(1.5, 8.0)
        self.assertTrue(backend.send_land(8.0).accepted)

        land = connection.mav.command_long_calls[-1]
        self.assertEqual(MavlinkConstants.MAV_CMD_NAV_LAND, land[2])
        self.assertEqual(1, len(connection.mav.command_long_calls))

    def test_close_only_releases_connection(self) -> None:
        backend, connection, _ = self.connect()

        backend.close()

        self.assertFalse(backend.is_open)
        self.assertEqual(1, connection.close_count)
        self.assertEqual([], connection.mav.command_long_calls)
        self.assertEqual([], connection.mav.velocity_calls)

    def test_close_and_reconnect_do_not_reuse_stale_flight_state(self) -> None:
        backend, connection, _ = self.connect()
        connection.messages.extend(
            [
                heartbeat(armed=True, main_mode=6),
                Message("GPS_RAW_INT", fix_type=3, satellites_visible=12),
                Message("LOCAL_POSITION_NED", x=4.0, y=5.0, z=-6.0, vx=0.1, vy=0.2, vz=0.3),
                Message("ESTIMATOR_STATUS", flags=2 | 4 | 8 | 32),
            ]
        )
        populated = backend.get_state()
        self.assertTrue(populated.armed)
        self.assertTrue(populated.position_valid)
        self.assertTrue(populated.velocity_valid)
        self.assertIsNotNone(populated.relative_altitude_m)

        backend.close()

        closed = backend.get_state()
        self.assertEqual(ConnectionState.DISCONNECTED, closed.connection_state)
        self.assertFalse(closed.armed)
        self.assertFalse(closed.offboard_active)
        self.assertFalse(closed.position_valid)
        self.assertFalse(closed.velocity_valid)
        self.assertIsNone(closed.gps_fix_type)
        self.assertIsNone(closed.relative_altitude_m)

        connection.messages.append(heartbeat())
        backend.connect(10.0)
        reconnected = backend.get_state()
        self.assertTrue(reconnected.connected)
        self.assertFalse(reconnected.position_valid)
        self.assertFalse(reconnected.velocity_valid)
        self.assertIsNone(reconnected.gps_fix_type)
        self.assertIsNone(reconnected.relative_altitude_m)


if __name__ == "__main__":
    unittest.main()
