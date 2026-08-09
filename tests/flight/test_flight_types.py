"""F1-2 unit tests for flight command and normalized state types."""

from __future__ import annotations

import math
import unittest

from uav_tracking.flight.types import ConnectionState, FlightState, VelocityCommand


class VelocityCommandTests(unittest.TestCase):
    def test_preserves_frozen_body_relative_command_semantics(self) -> None:
        command = VelocityCommand(forward=1, right=-2.5, up=0.25, yaw_rate=0.4)

        self.assertEqual(1.0, command.forward)
        self.assertEqual(-2.5, command.right)
        self.assertEqual(0.25, command.up)
        self.assertEqual(0.4, command.yaw_rate)
        self.assertFalse(command.is_zero)

    def test_zero_command_has_no_motion_intent(self) -> None:
        self.assertTrue(VelocityCommand.zero().is_zero)

    def test_rejects_non_numeric_boolean_and_non_finite_values(self) -> None:
        invalid_values = (None, "1", True, math.nan, math.inf, -math.inf)

        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises((TypeError, ValueError)):
                    VelocityCommand(value, 0.0, 0.0, 0.0)  # type: ignore[arg-type]


class FlightStateTests(unittest.TestCase):
    def test_armed_and_offboard_are_independent_nonexclusive_flags(self) -> None:
        state = FlightState(
            connection_state=ConnectionState.CONNECTED,
            timestamp=10.0,
            armed=True,
            mode="OFFBOARD",
            offboard_active=True,
        )

        self.assertTrue(state.connected)
        self.assertTrue(state.armed)
        self.assertTrue(state.offboard_active)

    def test_stale_connection_is_not_reported_as_connected(self) -> None:
        state = FlightState(ConnectionState.STALE, timestamp=10.0)

        self.assertFalse(state.connected)
        self.assertEqual(2.0, state.age_s(12.0))
        self.assertTrue(state.is_fresh(2.0, now=12.0))
        self.assertFalse(state.is_fresh(1.9, now=12.0))

    def test_unavailable_telemetry_remains_none_and_validity_false(self) -> None:
        state = FlightState(ConnectionState.DISCONNECTED, timestamp=0.0)

        self.assertIsNone(state.roll_deg)
        self.assertIsNone(state.battery_voltage)
        self.assertIsNone(state.battery_current_a)
        self.assertIsNone(state.battery_remaining)
        self.assertIsNone(state.battery_timestamp)
        self.assertIsNone(state.battery_age_s(1.0))
        self.assertFalse(state.is_battery_fresh(1.0, now=1.0))
        self.assertIsNone(state.gps_fix_type)
        self.assertIsNone(state.local_position_north_m)
        self.assertIsNone(state.local_position_east_m)
        self.assertIsNone(state.local_velocity_north_m_s)
        self.assertIsNone(state.local_velocity_east_m_s)
        self.assertIsNone(state.local_velocity_down_m_s)
        self.assertIsNone(state.relative_altitude_m)
        self.assertIsNone(state.estimator_timestamp)
        self.assertIsNone(state.estimator_age_s(1.0))
        self.assertFalse(state.is_estimator_fresh(1.0, now=1.0))
        self.assertFalse(state.position_valid)
        self.assertFalse(state.velocity_valid)
        self.assertFalse(state.horizontal_velocity_valid)
        self.assertFalse(state.vertical_velocity_valid)
        self.assertFalse(state.vertical_position_valid)
        self.assertIsNone(state.landed)

    def test_rejects_invalid_state_values(self) -> None:
        with self.assertRaises(TypeError):
            FlightState("connected", timestamp=0.0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            FlightState(ConnectionState.CONNECTED, timestamp=math.nan)
        with self.assertRaises(TypeError):
            FlightState(ConnectionState.CONNECTED, timestamp=0.0, armed=1)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            FlightState(
                ConnectionState.CONNECTED,
                timestamp=0.0,
                vertical_position_valid=1,  # type: ignore[arg-type]
            )
        with self.assertRaises(ValueError):
            FlightState(
                ConnectionState.CONNECTED,
                timestamp=0.0,
                local_velocity_north_m_s=math.inf,
            )
        with self.assertRaises(ValueError):
            FlightState(
                ConnectionState.CONNECTED,
                timestamp=0.0,
                estimator_timestamp=-0.1,
            )
        for field_name, value in (
            ("battery_voltage", -0.1),
            ("battery_current_a", -0.1),
            ("battery_remaining", -0.1),
            ("battery_remaining", 100.1),
            ("battery_timestamp", -0.1),
        ):
            with self.subTest(field_name=field_name, value=value):
                with self.assertRaises(ValueError):
                    FlightState(
                        ConnectionState.CONNECTED,
                        timestamp=0.0,
                        **{field_name: value},
                    )

    def test_estimator_freshness_uses_its_own_timestamp(self) -> None:
        state = FlightState(
            ConnectionState.CONNECTED,
            timestamp=20.0,
            estimator_timestamp=10.0,
        )

        self.assertEqual(0.5, state.estimator_age_s(10.5))
        self.assertTrue(state.is_estimator_fresh(0.5, now=10.5))
        self.assertFalse(state.is_estimator_fresh(0.49, now=10.5))
        with self.assertRaises(ValueError):
            FlightState(ConnectionState.CONNECTED, timestamp=0.0).age_s(-1.0)
        with self.assertRaises(ValueError):
            FlightState(
                ConnectionState.CONNECTED,
                timestamp=0.0,
                relative_altitude_m=math.nan,
            )

    def test_battery_freshness_uses_its_own_timestamp(self) -> None:
        state = FlightState(
            ConnectionState.CONNECTED,
            timestamp=20.0,
            battery_voltage=15.363,
            battery_current_a=0.76,
            battery_remaining=82.0,
            battery_timestamp=10.0,
        )

        self.assertEqual(0.5, state.battery_age_s(10.5))
        self.assertTrue(state.is_battery_fresh(0.5, now=10.5))
        self.assertFalse(state.is_battery_fresh(0.49, now=10.5))
        with self.assertRaises(ValueError):
            state.battery_age_s(9.9)
        with self.assertRaises(ValueError):
            state.is_battery_fresh(-0.1, now=10.5)


if __name__ == "__main__":
    unittest.main()
