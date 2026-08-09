"""Unit tests for safe, single-source mavlink-router deployment."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import subprocess
import tempfile
import unittest
from pathlib import Path

from uav_tracking.flight.config import load_flight_config
from uav_tracking.flight.router_deployment import (
    RouterDeploymentError,
    apply_mavlink_router_config,
    render_mavlink_router_config,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class RouterDeploymentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_flight_config(project_root=PROJECT_ROOT)

    def test_renders_router_and_flight_values_from_one_config(self) -> None:
        rendered = render_mavlink_router_config(self.config)

        self.assertIn("TcpServerPort = 5760", rendered)
        self.assertIn("Device = /dev/ttyTHS1", rendered)
        self.assertIn("Baud = 921600", rendered)
        self.assertIn("FlowControl = false", rendered)
        self.assertIn("Address = 192.168.3.25", rendered)
        self.assertIn("Port = 14550", rendered)
        self.assertEqual("192.168.3.67", self.config.deployment.ssh_address)
        self.assertEqual("jetson", self.config.deployment.ssh_user)

    def test_rejects_nonlocal_or_invalid_flight_tcp_endpoints(self) -> None:
        devices = (
            "/dev/ttyTHS1",
            "udp:127.0.0.1:14551",
            "tcp:192.168.3.67:5760",
            "tcp:127.0.0.1:not-a-port",
            "tcp:127.0.0.1:0",
            "tcp:127.0.0.1:65536",
        )
        for device in devices:
            with self.subTest(device=device):
                candidate = replace(
                    self.config,
                    connection=replace(self.config.connection, device=device),
                )
                with self.assertRaises(RouterDeploymentError):
                    render_mavlink_router_config(candidate)

    def test_apply_is_rejected_outside_linux(self) -> None:
        with self.assertRaisesRegex(RouterDeploymentError, "only be applied on Linux"):
            apply_mavlink_router_config(self.config, platform_name="win32")

    def test_apply_backs_up_installs_enables_restarts_and_checks_service(self) -> None:
        commands: list[tuple[str, ...]] = []
        with tempfile.TemporaryDirectory() as temporary_directory:
            target = Path(temporary_directory) / "main.conf"
            target.write_text("old config\n", encoding="utf-8")

            result = apply_mavlink_router_config(
                self.config,
                command_runner=lambda command: commands.append(tuple(command)),
                target_path=target,
                platform_name="linux",
                timestamp=datetime(2026, 8, 9, 10, 30, 45),
            )

        expected_backup = target.with_name("main.conf.backup-20260809-103045")
        self.assertEqual(target, result.config_path)
        self.assertEqual(expected_backup, result.backup_path)
        self.assertIn(("sudo", "-v"), commands)
        self.assertIn(
            ("sudo", "install", "-m", "0644", str(target), str(expected_backup)),
            commands,
        )
        install_commands = [
            command
            for command in commands
            if command[:4] == ("sudo", "install", "-m", "0644")
            and command[-1] == str(target)
        ]
        self.assertEqual(1, len(install_commands))
        staged_path = Path(install_commands[0][-2])
        self.assertFalse(staged_path.exists())
        self.assertIn(
            ("sudo", "systemctl", "enable", "mavlink-router.service"), commands
        )
        self.assertIn(
            ("sudo", "systemctl", "restart", "mavlink-router.service"), commands
        )
        self.assertIn(
            (
                "sudo",
                "systemctl",
                "is-active",
                "--quiet",
                "mavlink-router.service",
            ),
            commands,
        )

    def test_failed_restart_restores_the_backup(self) -> None:
        commands: list[tuple[str, ...]] = []
        restart_attempts = 0

        def runner(command: object) -> None:
            nonlocal restart_attempts
            selected = tuple(command)  # type: ignore[arg-type]
            commands.append(selected)
            if selected[:3] == ("sudo", "systemctl", "restart"):
                restart_attempts += 1
                if restart_attempts == 1:
                    raise subprocess.CalledProcessError(1, selected)

        with tempfile.TemporaryDirectory() as temporary_directory:
            target = Path(temporary_directory) / "main.conf"
            target.write_text("old config\n", encoding="utf-8")
            backup = target.with_name("main.conf.backup-20260809-103045")

            with self.assertRaisesRegex(RouterDeploymentError, "Unable to apply"):
                apply_mavlink_router_config(
                    self.config,
                    command_runner=runner,
                    target_path=target,
                    platform_name="linux",
                    timestamp=datetime(2026, 8, 9, 10, 30, 45),
                )

        self.assertIn(
            ("sudo", "install", "-m", "0644", str(backup), str(target)), commands
        )
        self.assertEqual(2, restart_attempts)


if __name__ == "__main__":
    unittest.main()
