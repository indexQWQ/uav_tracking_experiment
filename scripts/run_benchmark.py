"""Run or resume the configured Phase 1A person-tracking benchmark matrix."""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from collections import Counter
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from uav_tracking.person_search.benchmark import (  # noqa: E402
    DEFAULT_BENCHMARK_PATH,
    BenchmarkDefinition,
    BenchmarkJob,
    inspect_benchmark_job,
    load_benchmark_definition,
    plan_benchmark_jobs,
    write_benchmark_report,
)


LOGGER = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run or resume the sequential Phase 1A tracker-by-sequence benchmark."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_BENCHMARK_PATH,
        help="Benchmark matrix YAML, relative to the project root by default.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and list every matrix cell without creating outputs.",
    )
    parser.add_argument(
        "--max-runs",
        type=_non_negative_integer,
        default=1,
        help="Maximum new tracking runs to start; defaults to 1. Existing runs may still be evaluated.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    definition = load_benchmark_definition(args.config, project_root=PROJECT_ROOT)
    jobs = plan_benchmark_jobs(definition)
    states = {job.experiment_name: inspect_benchmark_job(job) for job in jobs}
    inconsistent = [name for name, state in states.items() if state == "inconsistent"]
    if inconsistent:
        joined = ", ".join(inconsistent)
        raise RuntimeError(f"Refusing to continue with incomplete output directories: {joined}")
    _log_plan(jobs, states, dry_run=args.dry_run)
    if args.dry_run:
        return 0

    runs_started = _execute_jobs(definition, jobs, args.max_runs)
    json_path, csv_path = write_benchmark_report(definition, jobs)
    final_counts = Counter(inspect_benchmark_job(job) for job in jobs)
    LOGGER.info(
        "[PERSON] benchmark paused runs_started=%d complete=%d pending=%d report=%s csv=%s",
        runs_started,
        final_counts["complete"],
        final_counts["pending"],
        json_path,
        csv_path,
    )
    return 0


def _execute_jobs(
    definition: BenchmarkDefinition,
    jobs: tuple[BenchmarkJob, ...],
    max_runs: int,
) -> int:
    runs_started = 0
    for job in jobs:
        state = inspect_benchmark_job(job)
        if state == "pending":
            if runs_started >= max_runs:
                continue
            _run_tracking(job)
            runs_started += 1
            state = inspect_benchmark_job(job)
        if state == "needs_evaluation":
            _run_missing_evaluations(definition, job)
        final_state = inspect_benchmark_job(job)
        if state != "complete" and final_state == "complete":
            LOGGER.info("[PERSON] benchmark cell complete=%s", job.experiment_name)
    return runs_started


def _run_tracking(job: BenchmarkJob) -> None:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "run_tracker.py"),
        "--config",
        str(job.sequence.experiment_config),
        "--tracker-config",
        str(job.tracker.path),
        "--experiment-name",
        job.experiment_name,
        "--no-save-video",
    ]
    LOGGER.info("[PERSON] benchmark starting=%s", job.experiment_name)
    _run_command(command, job.project_root)


def _run_missing_evaluations(definition: BenchmarkDefinition, job: BenchmarkJob) -> None:
    detection_output = job.output_directory / "detection_evaluation.json"
    if not detection_output.exists():
        _run_command(_detection_command(definition, job), job.project_root)
    tracking_output = job.output_directory / "tracking_evaluation.json"
    if not tracking_output.exists():
        _run_command(_tracking_command(definition, job), job.project_root)


def _detection_command(definition: BenchmarkDefinition, job: BenchmarkJob) -> list[str]:
    return [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "evaluate_detections.py"),
        "--detections",
        str(job.output_directory / "detections.csv"),
        "--ground-truth",
        str(job.sequence.ground_truth),
        "--expected-frame-count",
        str(job.sequence.expected_frame_count),
        "--iou-threshold",
        str(definition.iou_threshold),
        "--ignore-overlap-threshold",
        str(definition.ignore_overlap_threshold),
        "--minimum-confidence",
        str(job.sequence.minimum_confidence),
    ]


def _tracking_command(definition: BenchmarkDefinition, job: BenchmarkJob) -> list[str]:
    return [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "evaluate_tracks.py"),
        "--tracks",
        str(job.output_directory / "tracks.csv"),
        "--ground-truth",
        str(job.sequence.ground_truth),
        "--expected-frame-count",
        str(job.sequence.expected_frame_count),
        "--iou-threshold",
        str(definition.iou_threshold),
        "--ignore-overlap-threshold",
        str(definition.ignore_overlap_threshold),
    ]


def _run_command(command: list[str], project_root: Path) -> None:
    subprocess.run(command, cwd=project_root, check=True)


def _log_plan(
    jobs: tuple[BenchmarkJob, ...], states: dict[str, str], *, dry_run: bool
) -> None:
    counts = Counter(states.values())
    LOGGER.info(
        "[PERSON] benchmark plan jobs=%d pending=%d needs_evaluation=%d complete=%d dry_run=%s",
        len(jobs),
        counts["pending"],
        counts["needs_evaluation"],
        counts["complete"],
        dry_run,
    )
    if dry_run:
        for job in jobs:
            LOGGER.info(
                "[PERSON] benchmark cell status=%s sequence=%s tracker=%s experiment=%s",
                states[job.experiment_name],
                job.sequence.name,
                job.tracker.name,
                job.experiment_name,
            )


def _non_negative_integer(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
