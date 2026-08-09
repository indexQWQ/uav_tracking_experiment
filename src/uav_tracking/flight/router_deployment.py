"""Render and safely apply mavlink-router configuration on the Jetson."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .config import FlightConfig


ROUTER_CONFIG_PATH = Path("/etc/mavlink-router/main.conf")
ROUTER_SERVICE_NAME = "mavlink-router.service"


class RouterDeploymentError(RuntimeError):
    """Raised when router configuration is invalid or cannot be applied safely."""


@dataclass(frozen=True)
class RouterDeploymentResult:
    """Paths and service identity for one successful configuration application."""

    config_path: Path
    backup_path: Path | None
    service_name: str


CommandRunner = Callable[[Sequence[str]], None]


def render_mavlink_router_config(config: FlightConfig) -> str:
    """Render main.conf from the validated Flight configuration."""

    tcp_port = _local_tcp_port(config.connection.device)
    flow_control = "true" if config.router.flow_control else "false"
    return (
        "# Generated from configs/flight/jetson_pixhawk6c.yaml.\n"
        "# Do not edit this installed file directly; update the YAML and re-apply.\n"
        "\n"
        "[General]\n"
        f"TcpServerPort = {tcp_port}\n"
        "\n"
        "[UartEndpoint pixhawk_telem2]\n"
        f"Device = {config.router.uart_device}\n"
        f"Baud = {config.connection.baud}\n"
        f"FlowControl = {flow_control}\n"
        "\n"
        "[UdpEndpoint qgroundcontrol]\n"
        "Mode = Normal\n"
        f"Address = {config.router.qgroundcontrol_address}\n"
        f"Port = {config.router.qgroundcontrol_port}\n"
    )


def apply_mavlink_router_config(
    config: FlightConfig,
    *,
    command_runner: CommandRunner | None = None,
    target_path: Path = ROUTER_CONFIG_PATH,
    service_name: str = ROUTER_SERVICE_NAME,
    platform_name: str | None = None,
    timestamp: datetime | None = None,
) -> RouterDeploymentResult:
    """Install rendered config, enable/restart the service, and verify it is active.

    The CLI exposes only the fixed production target and service. Injectable values
    keep this operation fully fakeable in unit tests.
    """

    selected_platform = sys.platform if platform_name is None else platform_name
    if not selected_platform.startswith("linux"):
        raise RouterDeploymentError("Router configuration can only be applied on Linux")

    rendered = render_mavlink_router_config(config)
    runner = _run_checked if command_runner is None else command_runner
    target = Path(target_path)
    backup_path = None
    staged_path = _write_staged_config(rendered)
    installed = False

    try:
        runner(("sudo", "-v"))
        runner(("sudo", "install", "-d", "-m", "0755", str(target.parent)))

        if target.is_file():
            selected_time = datetime.now() if timestamp is None else timestamp
            backup_path = target.with_name(
                f"{target.name}.backup-{selected_time.strftime('%Y%m%d-%H%M%S')}"
            )
            runner(
                (
                    "sudo",
                    "install",
                    "-m",
                    "0644",
                    str(target),
                    str(backup_path),
                )
            )

        runner(("sudo", "install", "-m", "0644", str(staged_path), str(target)))
        installed = True
        runner(("sudo", "systemctl", "enable", service_name))
        runner(("sudo", "systemctl", "restart", service_name))
        runner(("sudo", "systemctl", "is-active", "--quiet", service_name))
    except (OSError, subprocess.CalledProcessError) as exc:
        rollback_error = _rollback_after_failure(
            runner,
            target=target,
            backup_path=backup_path,
            service_name=service_name,
            installed=installed,
        )
        detail = f"; rollback also failed: {rollback_error}" if rollback_error else ""
        raise RouterDeploymentError(f"Unable to apply router configuration: {exc}{detail}") from exc
    finally:
        staged_path.unlink(missing_ok=True)

    return RouterDeploymentResult(
        config_path=target,
        backup_path=backup_path,
        service_name=service_name,
    )


def _local_tcp_port(device: str) -> int:
    parts = device.split(":")
    if len(parts) != 3 or parts[0] != "tcp" or parts[1] not in {"127.0.0.1", "localhost"}:
        raise RouterDeploymentError(
            "connection.device must use tcp:127.0.0.1:PORT or tcp:localhost:PORT"
        )
    try:
        port = int(parts[2])
    except ValueError as exc:
        raise RouterDeploymentError("connection.device TCP port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise RouterDeploymentError("connection.device TCP port must be between 1 and 65535")
    return port


def _write_staged_config(contents: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix="mavlink-router-", suffix=".conf")
    path = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(contents)
        path.chmod(0o644)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _rollback_after_failure(
    runner: CommandRunner,
    *,
    target: Path,
    backup_path: Path | None,
    service_name: str,
    installed: bool,
) -> Exception | None:
    if not installed:
        return None
    try:
        if backup_path is not None:
            runner(("sudo", "install", "-m", "0644", str(backup_path), str(target)))
            runner(("sudo", "systemctl", "restart", service_name))
        else:
            runner(("sudo", "systemctl", "stop", service_name))
    except (OSError, subprocess.CalledProcessError) as exc:
        return exc
    return None


def _run_checked(command: Sequence[str]) -> None:
    subprocess.run(tuple(command), check=True)
