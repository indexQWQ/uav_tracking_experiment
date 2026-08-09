"""F1-2 unit tests for the FlightController configuration schema."""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import yaml

from uav_tracking.flight.config import FlightConfigError, load_flight_config


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class FlightConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)
        self.config = {
            "connection": {
                "device": "/dev/fake-flight-controller",
                "baud": 921600,
                "system_id": 1,
                "component_id": 1,
                "heartbeat_timeout_s": 3.0,
            },
            "router": {
                "uart_device": "/dev/fake-flight-uart",
                "qgroundcontrol_address": "192.168.3.25",
                "qgroundcontrol_port": 14550,
                "flow_control": False,
            },
            "deployment": {
                "ssh_address": "192.168.3.67",
                "ssh_user": "jetson",
            },
            "offboard": {
                "send_rate_hz": 20.0,
                "prestream_s": 1.5,
                "command_timeout_s": 0.5,
                "exit_mode": None,
            },
            "estimator": {"max_status_age_s": None},
            "limits": {
                "max_forward_m_s": None,
                "max_right_m_s": None,
                "max_up_m_s": None,
                "max_down_m_s": None,
                "max_yaw_rate_rad_s": None,
            },
        }

    def test_loads_repository_config_without_requiring_device_presence(self) -> None:
        loaded = load_flight_config(project_root=PROJECT_ROOT)

        self.assertEqual("tcp:127.0.0.1:5760", loaded.connection.device)
        self.assertEqual(921600, loaded.connection.baud)
        self.assertEqual(1, loaded.connection.system_id)
        self.assertEqual(1, loaded.connection.component_id)
        self.assertEqual("/dev/ttyTHS1", loaded.router.uart_device)
        self.assertEqual("192.168.3.25", loaded.router.qgroundcontrol_address)
        self.assertEqual(14550, loaded.router.qgroundcontrol_port)
        self.assertFalse(loaded.router.flow_control)
        self.assertEqual("192.168.3.67", loaded.deployment.ssh_address)
        self.assertEqual("jetson", loaded.deployment.ssh_user)
        self.assertEqual(20.0, loaded.offboard.send_rate_hz)
        self.assertEqual("POSCTL", loaded.offboard.exit_mode)
        self.assertEqual(2.5, loaded.estimator.max_status_age_s)
        self.assertTrue(loaded.limits.is_complete)
        self.assertEqual(0.5, loaded.limits.max_forward_m_s)
        self.assertEqual(0.5, loaded.limits.max_right_m_s)
        self.assertEqual(0.3, loaded.limits.max_up_m_s)
        self.assertEqual(0.3, loaded.limits.max_down_m_s)
        self.assertEqual(0.5, loaded.limits.max_yaw_rate_rad_s)

    def test_accepts_pymavlink_tcp_connection_string_without_opening_it(self) -> None:
        self.config["connection"]["device"] = "tcp:127.0.0.1:5760"

        loaded = self._load()

        self.assertEqual("tcp:127.0.0.1:5760", loaded.connection.device)
        self.assertEqual(921600, loaded.connection.baud)

    def test_accepts_explicit_exit_mode_and_complete_positive_limits(self) -> None:
        self.config["offboard"]["exit_mode"] = "Stabilized"
        self.config["limits"] = {
            "max_forward_m_s": 1.0,
            "max_right_m_s": 1.0,
            "max_up_m_s": 0.5,
            "max_down_m_s": 0.4,
            "max_yaw_rate_rad_s": 0.3,
        }

        loaded = self._load()

        self.assertEqual("Stabilized", loaded.offboard.exit_mode)
        self.assertTrue(loaded.limits.is_complete)

    def test_accepts_positive_estimator_freshness_and_rejects_invalid_values(self) -> None:
        self.config["estimator"]["max_status_age_s"] = 0.5
        self.assertEqual(0.5, self._load().estimator.max_status_age_s)

        for value in (0.0, -1.0, True, "1", float("nan"), float("inf")):
            with self.subTest(value=value):
                candidate = copy.deepcopy(self.config)
                candidate["estimator"]["max_status_age_s"] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_rejects_unknown_and_missing_fields(self) -> None:
        candidate = copy.deepcopy(self.config)
        candidate["connection"]["unexpected"] = 1
        with self.assertRaisesRegex(FlightConfigError, "unexpected fields"):
            self._load(candidate)

        candidate = copy.deepcopy(self.config)
        del candidate["offboard"]["command_timeout_s"]
        with self.assertRaisesRegex(FlightConfigError, "missing required fields"):
            self._load(candidate)

        candidate = copy.deepcopy(self.config)
        candidate["connection"][1] = "invalid YAML key type"
        with self.assertRaisesRegex(FlightConfigError, "non-string fields"):
            self._load(candidate)

    def test_rejects_invalid_connection_identity_and_timing(self) -> None:
        cases = (
            ("baud", True),
            ("system_id", 0),
            ("component_id", 256),
            ("heartbeat_timeout_s", 0.0),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                candidate = copy.deepcopy(self.config)
                candidate["connection"][field] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_rejects_invalid_router_values(self) -> None:
        cases = (
            ("uart_device", "ttyTHS1"),
            ("qgroundcontrol_address", "not-an-ip"),
            ("qgroundcontrol_address", "127.0.0.1"),
            ("qgroundcontrol_address", "224.0.0.1"),
            ("qgroundcontrol_port", 0),
            ("qgroundcontrol_port", 65536),
            ("flow_control", "false"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                candidate = copy.deepcopy(self.config)
                candidate["router"][field] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_rejects_invalid_ssh_deployment_values(self) -> None:
        cases = (
            ("ssh_address", "not-an-ip"),
            ("ssh_address", "127.0.0.1"),
            ("ssh_address", "224.0.0.1"),
            ("ssh_user", ""),
            ("ssh_user", "jetson; reboot"),
            ("ssh_user", "Jetson"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                candidate = copy.deepcopy(self.config)
                candidate["deployment"][field] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_enforces_px4_offboard_minimums(self) -> None:
        cases = (("send_rate_hz", 2.0), ("prestream_s", 1.0))
        for field, value in cases:
            with self.subTest(field=field):
                candidate = copy.deepcopy(self.config)
                candidate["offboard"][field] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_rejects_invalid_or_nonpositive_limits(self) -> None:
        for value in (0.0, -1.0, True, "1", float("nan"), float("inf")):
            with self.subTest(value=value):
                candidate = copy.deepcopy(self.config)
                candidate["limits"]["max_forward_m_s"] = value
                with self.assertRaises(FlightConfigError):
                    self._load(candidate)

    def test_rejects_empty_or_non_mapping_yaml(self) -> None:
        path = self.root / "flight.yaml"
        path.write_text("[]\n", encoding="utf-8")
        with self.assertRaisesRegex(FlightConfigError, "YAML mapping"):
            load_flight_config(path, project_root=self.root)

    def _load(self, config: dict[str, object] | None = None):
        path = self.root / "flight.yaml"
        selected = self.config if config is None else config
        path.write_text(yaml.safe_dump(selected, sort_keys=False), encoding="utf-8")
        return load_flight_config(path, project_root=self.root)


if __name__ == "__main__":
    unittest.main()
