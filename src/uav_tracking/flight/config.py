"""Load and validate FlightController configuration without opening hardware."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import IPv4Address, AddressValueError
import math
from numbers import Real
from pathlib import Path
import re
from typing import Any

import yaml


DEFAULT_FLIGHT_CONFIG_PATH = Path("configs/flight/jetson_pixhawk6c.yaml")


class FlightConfigError(ValueError):
    """Raised when FlightController configuration is missing or unsafe to parse."""


@dataclass(frozen=True)
class ConnectionConfig:
    """Target link parameters and heartbeat health threshold."""

    device: str
    baud: int
    system_id: int
    component_id: int
    heartbeat_timeout_s: float


@dataclass(frozen=True)
class RouterConfig:
    """Deployment values used to render mavlink-router's Jetson config."""

    uart_device: str
    qgroundcontrol_address: str
    qgroundcontrol_port: int
    flow_control: bool


@dataclass(frozen=True)
class JetsonDeploymentConfig:
    """Mutable network identity used to form the external SSH target."""

    ssh_address: str
    ssh_user: str


@dataclass(frozen=True)
class OffboardConfig:
    """Offboard sender timing and explicitly configured exit policy."""

    send_rate_hz: float
    prestream_s: float
    command_timeout_s: float
    exit_mode: str | None


@dataclass(frozen=True)
class EstimatorConfig:
    """Estimator freshness policy; ``None`` keeps armed translation disabled."""

    max_status_age_s: float | None


@dataclass(frozen=True)
class VelocityLimits:
    """Application-level positive magnitudes; ``None`` means not yet decided."""

    max_forward_m_s: float | None
    max_right_m_s: float | None
    max_up_m_s: float | None
    max_down_m_s: float | None
    max_yaw_rate_rad_s: float | None

    @property
    def is_complete(self) -> bool:
        """Whether every application-level limit has been explicitly configured."""

        return all(
            value is not None
            for value in (
                self.max_forward_m_s,
                self.max_right_m_s,
                self.max_up_m_s,
                self.max_down_m_s,
                self.max_yaw_rate_rad_s,
            )
        )


@dataclass(frozen=True)
class FlightConfig:
    """Fully validated FlightController configuration with source provenance."""

    config_path: Path
    connection: ConnectionConfig
    router: RouterConfig
    deployment: JetsonDeploymentConfig
    offboard: OffboardConfig
    estimator: EstimatorConfig
    limits: VelocityLimits


def load_flight_config(
    config_path: str | Path = DEFAULT_FLIGHT_CONFIG_PATH,
    *,
    project_root: str | Path | None = None,
) -> FlightConfig:
    """Load a YAML config without importing pymavlink or touching its device."""

    root = _resolve_project_root(project_root)
    resolved_path = _resolve_path(config_path, root)
    data = _load_yaml_mapping(resolved_path)
    _require_exact_keys(
        data,
        ("connection", "router", "deployment", "offboard", "estimator", "limits"),
        "Flight config",
    )

    return FlightConfig(
        config_path=resolved_path,
        connection=_parse_connection(data["connection"]),
        router=_parse_router(data["router"]),
        deployment=_parse_deployment(data["deployment"]),
        offboard=_parse_offboard(data["offboard"]),
        estimator=_parse_estimator(data["estimator"]),
        limits=_parse_limits(data["limits"]),
    )


def _parse_connection(value: object) -> ConnectionConfig:
    data = _require_mapping(value, "connection")
    fields = ("device", "baud", "system_id", "component_id", "heartbeat_timeout_s")
    _require_exact_keys(data, fields, "connection")
    return ConnectionConfig(
        device=_require_nonempty_string(data["device"], "connection.device"),
        baud=_require_integer(data["baud"], "connection.baud", minimum=1),
        system_id=_require_integer(
            data["system_id"], "connection.system_id", minimum=1, maximum=255
        ),
        component_id=_require_integer(
            data["component_id"], "connection.component_id", minimum=1, maximum=255
        ),
        heartbeat_timeout_s=_require_positive_number(
            data["heartbeat_timeout_s"], "connection.heartbeat_timeout_s"
        ),
    )


def _parse_router(value: object) -> RouterConfig:
    data = _require_mapping(value, "router")
    fields = (
        "uart_device",
        "qgroundcontrol_address",
        "qgroundcontrol_port",
        "flow_control",
    )
    _require_exact_keys(data, fields, "router")

    uart_device = _require_nonempty_string(data["uart_device"], "router.uart_device")
    if not uart_device.startswith("/dev/"):
        raise FlightConfigError("router.uart_device must be an absolute /dev path")

    return RouterConfig(
        uart_device=uart_device,
        qgroundcontrol_address=_require_unicast_ipv4(
            data["qgroundcontrol_address"], "router.qgroundcontrol_address"
        ),
        qgroundcontrol_port=_require_integer(
            data["qgroundcontrol_port"],
            "router.qgroundcontrol_port",
            minimum=1,
            maximum=65535,
        ),
        flow_control=_require_boolean(data["flow_control"], "router.flow_control"),
    )


def _parse_deployment(value: object) -> JetsonDeploymentConfig:
    data = _require_mapping(value, "deployment")
    _require_exact_keys(data, ("ssh_address", "ssh_user"), "deployment")
    ssh_user = _require_nonempty_string(data["ssh_user"], "deployment.ssh_user")
    if re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", ssh_user) is None:
        raise FlightConfigError(
            "deployment.ssh_user must be a simple Linux account name"
        )
    return JetsonDeploymentConfig(
        ssh_address=_require_unicast_ipv4(
            data["ssh_address"], "deployment.ssh_address"
        ),
        ssh_user=ssh_user,
    )


def _parse_offboard(value: object) -> OffboardConfig:
    data = _require_mapping(value, "offboard")
    fields = ("send_rate_hz", "prestream_s", "command_timeout_s", "exit_mode")
    _require_exact_keys(data, fields, "offboard")

    send_rate_hz = _require_positive_number(data["send_rate_hz"], "offboard.send_rate_hz")
    if send_rate_hz <= 2.0:
        raise FlightConfigError("offboard.send_rate_hz must be greater than PX4's 2 Hz minimum")
    prestream_s = _require_positive_number(data["prestream_s"], "offboard.prestream_s")
    if prestream_s <= 1.0:
        raise FlightConfigError("offboard.prestream_s must be greater than PX4's 1 s minimum")

    exit_mode_value = data["exit_mode"]
    exit_mode = None
    if exit_mode_value is not None:
        exit_mode = _require_nonempty_string(exit_mode_value, "offboard.exit_mode")

    return OffboardConfig(
        send_rate_hz=send_rate_hz,
        prestream_s=prestream_s,
        command_timeout_s=_require_positive_number(
            data["command_timeout_s"], "offboard.command_timeout_s"
        ),
        exit_mode=exit_mode,
    )


def _parse_estimator(value: object) -> EstimatorConfig:
    data = _require_mapping(value, "estimator")
    _require_exact_keys(data, ("max_status_age_s",), "estimator")
    max_status_age_s = data["max_status_age_s"]
    return EstimatorConfig(
        max_status_age_s=(
            None
            if max_status_age_s is None
            else _require_positive_number(
                max_status_age_s, "estimator.max_status_age_s"
            )
        )
    )


def _parse_limits(value: object) -> VelocityLimits:
    data = _require_mapping(value, "limits")
    fields = (
        "max_forward_m_s",
        "max_right_m_s",
        "max_up_m_s",
        "max_down_m_s",
        "max_yaw_rate_rad_s",
    )
    _require_exact_keys(data, fields, "limits")
    parsed = {
        field: None if data[field] is None else _require_positive_number(data[field], f"limits.{field}")
        for field in fields
    }
    return VelocityLimits(**parsed)


def _resolve_project_root(project_root: str | Path | None) -> Path:
    if project_root is None:
        return Path(__file__).resolve().parents[3]
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise FlightConfigError(f"Project root does not exist or is not a directory: {root}")
    return root


def _resolve_path(value: object, root: Path) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise FlightConfigError("Flight config path must be a non-empty string or Path")
    path = Path(value).expanduser()
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FlightConfigError(f"Flight config does not exist or is not a file: {path}")
    try:
        with path.open("r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise FlightConfigError(f"Unable to read flight config '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise FlightConfigError(f"Flight config '{path}' must contain a YAML mapping at its root")
    return data


def _require_mapping(value: object, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise FlightConfigError(f"'{field}' must be a YAML mapping")
    return value


def _require_exact_keys(
    data: Mapping[str, Any], expected: tuple[str, ...], context: str
) -> None:
    non_string_keys = [repr(key) for key in data if not isinstance(key, str)]
    if non_string_keys:
        raise FlightConfigError(
            f"{context} contains non-string fields: {', '.join(non_string_keys)}"
        )
    expected_set = set(expected)
    missing = sorted(expected_set - set(data))
    unexpected = sorted(set(data) - expected_set)
    if missing:
        raise FlightConfigError(f"{context} is missing required fields: {', '.join(missing)}")
    if unexpected:
        raise FlightConfigError(f"{context} contains unexpected fields: {', '.join(unexpected)}")


def _require_nonempty_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FlightConfigError(f"{field} must be a non-empty string")
    return value.strip()


def _require_integer(value: object, field: str, *, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FlightConfigError(f"{field} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        suffix = f" and at most {maximum}" if maximum is not None else ""
        raise FlightConfigError(f"{field} must be at least {minimum}{suffix}")
    return value


def _require_boolean(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise FlightConfigError(f"{field} must be a boolean")
    return value


def _require_unicast_ipv4(value: object, field: str) -> str:
    selected = _require_nonempty_string(value, field)
    try:
        address = IPv4Address(selected)
    except AddressValueError as exc:
        raise FlightConfigError(f"{field} must be a valid IPv4 address") from exc
    if address.is_unspecified or address.is_loopback or address.is_multicast:
        raise FlightConfigError(
            f"{field} must be a unicast non-loopback IPv4 address"
        )
    return str(address)


def _require_positive_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise FlightConfigError(f"{field} must be a real number")
    converted = float(value)
    if not math.isfinite(converted) or converted <= 0.0:
        raise FlightConfigError(f"{field} must be finite and greater than zero")
    return converted
