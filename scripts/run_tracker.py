"""CLI entry point for one YAML-selected Phase 1A person tracker."""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from uav_tracking.person_search.config import DEFAULT_CONFIG_PATH, load_experiment_config  # noqa: E402
from uav_tracking.person_search.experiment import (  # noqa: E402
    PersonTrackingExperiment,
    select_tracker_config,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run one Phase 1A person experiment using a validated Tracker YAML."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Experiment YAML path, relative to the project root by default.",
    )
    parser.add_argument(
        "--tracker-config",
        type=Path,
        required=True,
        help="Tracker YAML listed in the experiment config, relative to the project root.",
    )
    parser.add_argument(
        "--experiment-name",
        required=True,
        help="New directory name below outputs/person; existing directories are never overwritten.",
    )
    parser.add_argument(
        "--no-save-video",
        action="store_true",
        help="Skip annotated MP4 encoding while retaining CSV/JSON benchmark outputs.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config = load_experiment_config(args.config, project_root=PROJECT_ROOT)
    if args.no_save_video:
        config = replace(config, runtime=replace(config.runtime, save_video=False))
    tracker = select_tracker_config(config, args.tracker_config)
    result = PersonTrackingExperiment(config, args.experiment_name, tracker).run()
    logging.info(
        "[PERSON] completed tracker=%s frames=%d output_fps=%.3f size=%dx%d output=%s",
        tracker.name,
        result.frames_written,
        result.fps,
        result.frame_size[0],
        result.frame_size[1],
        result.output_path,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
