"""Static safety contract for the root Jetson router reload helper."""

from __future__ import annotations

import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = PROJECT_ROOT / "reload_mavlink_config.sh"


class ReloadMavlinkScriptTests(unittest.TestCase):
    def test_root_script_uses_preview_confirmation_and_safe_apply_path(self) -> None:
        contents = SCRIPT_PATH.read_text(encoding="utf-8")

        self.assertTrue(contents.startswith("#!/usr/bin/env bash\n"))
        self.assertIn('python_bin="/usr/bin/python3"', contents)
        self.assertIn('flight_config="${project_root}/configs/flight/jetson_pixhawk6c.yaml"', contents)
        self.assertIn('if [[ "$(uname -s)" != "Linux" ]]', contents)
        self.assertIn("Type DISARMED", contents)
        self.assertIn('[[ "${confirmation}" != "DISARMED" ]]', contents)
        self.assertIn("--apply \\\n    --confirm-disarmed", contents)
        self.assertIn("systemctl is-enabled mavlink-router.service", contents)
        self.assertIn("systemctl is-active mavlink-router.service", contents)

        preview_position = contents.index(
            '"${python_bin}" "${configure_script}" --config "${flight_config}"'
        )
        confirmation_position = contents.index("Type DISARMED")
        apply_position = contents.index("    --apply")
        self.assertLess(preview_position, confirmation_position)
        self.assertLess(confirmation_position, apply_position)

    def test_root_script_does_not_implement_flight_or_uart_control(self) -> None:
        contents = SCRIPT_PATH.read_text(encoding="utf-8")

        forbidden = (
            "mavlink_connection",
            "command_long_send",
            "set_position_target",
            "/dev/ttyTHS1",
            "systemctl restart",
        )
        for value in forbidden:
            with self.subTest(value=value):
                self.assertNotIn(value, contents)


if __name__ == "__main__":
    unittest.main()
