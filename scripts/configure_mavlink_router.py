"""Validate, preview, or apply Jetson mavlink-router deployment settings."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from uav_tracking.flight.config import (  # noqa: E402
    DEFAULT_FLIGHT_CONFIG_PATH,
    FlightConfigError,
    load_flight_config,
)
from uav_tracking.flight.router_deployment import (  # noqa: E402
    RouterDeploymentError,
    apply_mavlink_router_config,
    render_mavlink_router_config,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Render /etc/mavlink-router/main.conf from the Jetson Flight YAML. "
            "Without --apply, this command is read-only."
        )
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_FLIGHT_CONFIG_PATH),
        help="Flight YAML relative to the repository root",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Back up and install main.conf, then enable/restart the service",
    )
    parser.add_argument(
        "--confirm-disarmed",
        action="store_true",
        help="Required with --apply; confirms the aircraft is DISARMED",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.apply and not args.confirm_disarmed:
        print(
            "ERROR: --apply requires --confirm-disarmed because restarting the router "
            "temporarily interrupts the MAVLink link.",
            file=sys.stderr,
        )
        return 2
    if args.confirm_disarmed and not args.apply:
        print("ERROR: --confirm-disarmed is only valid with --apply.", file=sys.stderr)
        return 2

    try:
        config = load_flight_config(args.config, project_root=PROJECT_ROOT)
        rendered = render_mavlink_router_config(config)
        print(
            f"# SSH_TARGET={config.deployment.ssh_user}@"
            f"{config.deployment.ssh_address}"
        )
        print(rendered, end="")

        if not args.apply:
            print("\nCHECK_OK: no files or services were changed.")
            return 0

        result = apply_mavlink_router_config(config)
    except (FlightConfigError, RouterDeploymentError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"APPLIED_CONFIG={result.config_path}")
    print(f"SERVICE={result.service_name} enabled_and_active")
    if result.backup_path is not None:
        print(f"BACKUP={result.backup_path}")
    else:
        print("BACKUP=none (no previous config existed)")
    print("No PX4 parameters, ARM state, Offboard mode, or motion commands were changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
