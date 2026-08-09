"""Plan, resume, and summarize the Phase 1A person-tracking benchmark matrix."""

from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from uav_tracking.person_search.config import (
    ConfigError,
    load_experiment_config,
    load_tracker_config,
)


DEFAULT_BENCHMARK_PATH = Path("configs/benchmarks/phase1a_visdrone_mot_val_imgsz960.yaml")
RUN_OUTPUTS = ("summary.json", "detections.csv", "tracks.csv")
EVALUATION_OUTPUTS = ("detection_evaluation.json", "tracking_evaluation.json")
JOB_STATES = ("pending", "needs_evaluation", "complete", "inconsistent")
_SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass(frozen=True)
class BenchmarkSequence:
    """One VisDrone sequence and its fixed Phase 1A experiment inputs."""

    name: str
    experiment_config: Path
    source: Path
    ground_truth: Path
    expected_frame_count: int
    minimum_confidence: float


@dataclass(frozen=True)
class BenchmarkTracker:
    """One tracker configuration selected for the comparison matrix."""

    name: str
    path: Path
    with_reid: bool


@dataclass(frozen=True)
class BenchmarkDefinition:
    """Validated benchmark inputs loaded from one YAML manifest."""

    name: str
    config_path: Path
    project_root: Path
    sequences: tuple[BenchmarkSequence, ...]
    trackers: tuple[BenchmarkTracker, ...]
    iou_threshold: float
    ignore_overlap_threshold: float

    @property
    def report_directory(self) -> Path:
        return self.project_root / "outputs" / "person" / "benchmarks" / self.name


@dataclass(frozen=True)
class BenchmarkJob:
    """One sequence and tracker cell in a benchmark matrix."""

    benchmark_name: str
    project_root: Path
    sequence: BenchmarkSequence
    tracker: BenchmarkTracker

    @property
    def experiment_name(self) -> str:
        return f"{self.benchmark_name}__{self.sequence.name}__{self.tracker.name}"

    @property
    def output_directory(self) -> Path:
        return self.project_root / "outputs" / "person" / self.experiment_name


def load_benchmark_definition(
    path: str | Path = DEFAULT_BENCHMARK_PATH,
    *,
    project_root: str | Path | None = None,
) -> BenchmarkDefinition:
    """Load and validate one Phase 1A benchmark matrix manifest."""

    root = _project_root(project_root)
    config_path = _resolve(path, root)
    data = _load_yaml(config_path)
    required = ("name", "sequences", "trackers", "iou_threshold", "ignore_overlap_threshold")
    _require_fields(data, required, "Benchmark config")
    name = _name(data["name"], "Benchmark name")
    trackers = _load_trackers(data["trackers"], root)
    sequences = _load_sequences(data["sequences"], root, trackers)
    return BenchmarkDefinition(
        name=name,
        config_path=config_path,
        project_root=root,
        sequences=sequences,
        trackers=trackers,
        iou_threshold=_probability(data["iou_threshold"], "iou_threshold"),
        ignore_overlap_threshold=_probability(
            data["ignore_overlap_threshold"], "ignore_overlap_threshold"
        ),
    )


def plan_benchmark_jobs(definition: BenchmarkDefinition) -> tuple[BenchmarkJob, ...]:
    """Return the deterministic sequence-major benchmark matrix."""

    jobs = tuple(
        BenchmarkJob(definition.name, definition.project_root, sequence, tracker)
        for sequence in definition.sequences
        for tracker in definition.trackers
    )
    names = [job.experiment_name.casefold() for job in jobs]
    if len(set(names)) != len(names):
        raise ConfigError("Benchmark matrix produces duplicate experiment names")
    return jobs


def inspect_job_directory(output_directory: Path) -> str:
    """Classify one output directory without modifying it."""

    if not output_directory.exists():
        return "pending"
    if not output_directory.is_dir():
        return "inconsistent"
    run_presence = [bool((output_directory / name).is_file()) for name in RUN_OUTPUTS]
    if not all(run_presence):
        return "inconsistent"
    evaluation_presence = [
        bool((output_directory / name).is_file()) for name in EVALUATION_OUTPUTS
    ]
    return "complete" if all(evaluation_presence) else "needs_evaluation"


def inspect_benchmark_job(job: BenchmarkJob) -> str:
    """Classify one planned benchmark job from its expected output directory."""

    return inspect_job_directory(job.output_directory)


def build_benchmark_report(
    definition: BenchmarkDefinition, jobs: Sequence[BenchmarkJob]
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Build one partial or complete benchmark report from recorded outputs."""

    rows = [_job_row(job, inspect_benchmark_job(job)) for job in jobs]
    counts = Counter(str(row["status"]) for row in rows)
    report: dict[str, object] = {
        "schema_version": 1,
        "benchmark": definition.name,
        "benchmark_config": str(definition.config_path),
        "matrix": {
            "sequences": len(definition.sequences),
            "trackers": len(definition.trackers),
            "jobs": len(jobs),
        },
        "status_counts": {state: counts.get(state, 0) for state in JOB_STATES},
        "tracker_aggregates": _tracker_aggregates(definition, rows),
        "jobs": rows,
    }
    return report, rows


def write_benchmark_report(
    definition: BenchmarkDefinition, jobs: Sequence[BenchmarkJob]
) -> tuple[Path, Path]:
    """Atomically update the benchmark JSON and flat CSV reports."""

    report, rows = build_benchmark_report(definition, jobs)
    directory = definition.report_directory
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "benchmark_summary.json"
    csv_path = directory / "benchmark_jobs.csv"
    _write_json_atomic(json_path, report)
    _write_csv_atomic(csv_path, rows)
    return json_path, csv_path


def _load_trackers(value: object, root: Path) -> tuple[BenchmarkTracker, ...]:
    paths = _path_list(value, root, "trackers")
    if len(paths) != 7 or len({str(path).casefold() for path in paths}) != 7:
        raise ConfigError("Benchmark trackers must contain exactly seven unique paths")
    trackers = []
    for path in paths:
        config = load_tracker_config(path, project_root=root)
        trackers.append(BenchmarkTracker(config.name, config.path, config.with_reid))
    if len({tracker.name.casefold() for tracker in trackers}) != len(trackers):
        raise ConfigError("Benchmark tracker filenames must have unique stems")
    return tuple(trackers)


def _load_sequences(
    value: object, root: Path, trackers: Sequence[BenchmarkTracker]
) -> tuple[BenchmarkSequence, ...]:
    if not _is_sequence(value) or not value:
        raise ConfigError("Benchmark sequences must be a non-empty YAML list")
    sequences = tuple(_load_sequence(item, root, trackers) for item in value)
    if len({item.name.casefold() for item in sequences}) != len(sequences):
        raise ConfigError("Benchmark sequence names must be unique")
    return sequences


def _load_sequence(
    value: object, root: Path, trackers: Sequence[BenchmarkTracker]
) -> BenchmarkSequence:
    if not isinstance(value, Mapping):
        raise ConfigError("Each benchmark sequence must be a YAML mapping")
    _require_fields(value, ("name", "experiment_config", "ground_truth", "frame_count"), "Sequence")
    name = _name(value["name"], "Sequence name")
    experiment_path = _resolve(value["experiment_config"], root)
    config = load_experiment_config(experiment_path, project_root=root)
    ground_truth = _required_file(value["ground_truth"], root, "Ground Truth")
    frame_count = _positive_integer(value["frame_count"], "frame_count")
    _validate_sequence_source(config.source, frame_count)
    configured_trackers = {str(item.path).casefold() for item in config.trackers}
    missing = [item.name for item in trackers if str(item.path).casefold() not in configured_trackers]
    if missing:
        raise ConfigError(f"Sequence '{name}' does not list tracker(s): {', '.join(missing)}")
    return BenchmarkSequence(
        name, config.config_path, config.source, ground_truth, frame_count, config.inference.conf
    )


def _validate_sequence_source(source: Path, expected_frame_count: int) -> None:
    if not source.is_dir():
        raise ConfigError(f"Benchmark sequence source must be a JPG directory: {source}")
    jpg_count = sum(
        1 for path in source.iterdir() if path.is_file() and path.suffix.casefold() == ".jpg"
    )
    if jpg_count != expected_frame_count:
        raise ConfigError(
            f"Benchmark frame_count {expected_frame_count} does not match {jpg_count} JPGs: {source}"
        )


def _job_row(job: BenchmarkJob, status: str) -> dict[str, object]:
    row = _empty_row(job, status)
    if status != "complete":
        return row
    summary = _read_json(job.output_directory / "summary.json")
    detection = _read_json(job.output_directory / "detection_evaluation.json")
    tracking = _read_json(job.output_directory / "tracking_evaluation.json")
    _validate_recorded_paths(job, summary, detection, tracking)
    row.update(
        frames_processed=_integer(summary, "frames_processed"),
        timed_frames=max(
            _integer(summary, "frames_processed")
            - _integer(summary, "warmup_frames_excluded"),
            0,
        ),
        fps=_finite(summary, "fps", positive=True),
        detection_precision=_finite(detection, "precision"),
        detection_recall=_finite(detection, "recall"),
        detection_f1=_finite(detection, "f1"),
        hota=_finite(tracking, "hota"),
        mota=_finite(tracking, "mota"),
        idf1=_finite(tracking, "idf1"),
        identity_switches=_integer(tracking, "identity_switches"),
        ground_truth_detections=_integer(tracking, "ground_truth_detections"),
        clear_false_positives=_integer(tracking, "clear_false_positives"),
        clear_false_negatives=_integer(tracking, "clear_false_negatives"),
        identity_true_positives=_integer(tracking, "identity_true_positives"),
        identity_false_positives=_integer(tracking, "identity_false_positives"),
        identity_false_negatives=_integer(tracking, "identity_false_negatives"),
    )
    return row


def _empty_row(job: BenchmarkJob, status: str) -> dict[str, object]:
    return {
        "sequence": job.sequence.name,
        "tracker": job.tracker.name,
        "tracker_with_reid": job.tracker.with_reid,
        "experiment_name": job.experiment_name,
        "status": status,
        "frames_processed": None,
        "timed_frames": None,
        "fps": None,
        "detection_precision": None,
        "detection_recall": None,
        "detection_f1": None,
        "hota": None,
        "mota": None,
        "idf1": None,
        "identity_switches": None,
        "ground_truth_detections": None,
        "clear_false_positives": None,
        "clear_false_negatives": None,
        "identity_true_positives": None,
        "identity_false_positives": None,
        "identity_false_negatives": None,
    }


def _tracker_aggregates(
    definition: BenchmarkDefinition, rows: Sequence[dict[str, object]]
) -> list[dict[str, object]]:
    aggregates = []
    for tracker in definition.trackers:
        completed = [
            row
            for row in rows
            if row["tracker"] == tracker.name and row["status"] == "complete"
        ]
        aggregates.append(_tracker_aggregate(tracker, completed, len(definition.sequences)))
    return aggregates


def _tracker_aggregate(
    tracker: BenchmarkTracker, rows: Sequence[dict[str, object]], sequence_count: int
) -> dict[str, object]:
    result: dict[str, object] = {
        "tracker": tracker.name,
        "tracker_with_reid": tracker.with_reid,
        "sequences_completed": len(rows),
        "sequences_total": sequence_count,
        "complete": len(rows) == sequence_count,
        "weighted_fps": None,
        "macro_hota": None,
        "micro_mota": None,
        "micro_idf1": None,
        "identity_switches": None,
    }
    if not rows:
        return result
    timed_frames = _sum(rows, "timed_frames")
    seconds = sum(float(row["timed_frames"]) / float(row["fps"]) for row in rows)
    gt = _sum(rows, "ground_truth_detections")
    idtp = _sum(rows, "identity_true_positives")
    idfp = _sum(rows, "identity_false_positives")
    idfn = _sum(rows, "identity_false_negatives")
    identity_denominator = 2 * idtp + idfp + idfn
    result.update(
        weighted_fps=timed_frames / seconds if seconds else None,
        macro_hota=sum(float(row["hota"]) for row in rows) / len(rows),
        micro_mota=None
        if not gt
        else 1.0
        - (
            _sum(rows, "clear_false_positives")
            + _sum(rows, "clear_false_negatives")
            + _sum(rows, "identity_switches")
        )
        / gt,
        micro_idf1=(2 * idtp) / identity_denominator if identity_denominator else None,
        identity_switches=_sum(rows, "identity_switches"),
    )
    return result


def _validate_recorded_paths(
    job: BenchmarkJob,
    summary: Mapping[str, object],
    detection: Mapping[str, object],
    tracking: Mapping[str, object],
) -> None:
    expected = (
        (summary, "experiment_config", job.sequence.experiment_config),
        (summary, "tracker_config", job.tracker.path),
        (detection, "ground_truth", job.sequence.ground_truth),
        (tracking, "ground_truth", job.sequence.ground_truth),
    )
    for payload, field, path in expected:
        if Path(str(payload.get(field, ""))).resolve() != path.resolve():
            raise RuntimeError(f"Recorded {field} does not match benchmark job: {job.experiment_name}")
    if summary.get("save_video") is not False:
        raise RuntimeError(f"Benchmark job unexpectedly saved video: {job.experiment_name}")


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    temporary.replace(path)


def _write_csv_atomic(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    fields = list(rows[0]) if rows else []
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def _read_json(path: Path) -> Mapping[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to read benchmark result '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Benchmark result must contain a JSON object: {path}")
    return data


def _load_yaml(path: Path) -> Mapping[str, Any]:
    if not path.is_file():
        raise ConfigError(f"Benchmark config does not exist: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"Unable to read benchmark config '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Benchmark config must contain a YAML mapping at its root")
    return data


def _project_root(value: str | Path | None) -> Path:
    root = Path(__file__).resolve().parents[3] if value is None else Path(value).resolve()
    if not root.is_dir():
        raise ConfigError(f"Project root does not exist: {root}")
    return root


def _path_list(value: object, root: Path, field: str) -> tuple[Path, ...]:
    if not _is_sequence(value):
        raise ConfigError(f"Benchmark {field} must be a YAML list")
    return tuple(_required_file(item, root, "Tracker config") for item in value)


def _required_file(value: object, root: Path, label: str) -> Path:
    path = _resolve(value, root)
    if not path.is_file():
        raise ConfigError(f"{label} does not exist: {path}")
    return path


def _resolve(value: object, root: Path) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ConfigError("Benchmark paths must be non-empty strings")
    path = Path(value).expanduser()
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def _name(value: object, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_NAME.fullmatch(value):
        raise ConfigError(f"{label} must contain only lowercase letters, digits, '-' or '_'")
    return value


def _probability(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ConfigError(f"Benchmark {field} must be a number between 0 and 1")
    return float(value)


def _positive_integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"Benchmark {field} must be an integer greater than zero")
    return value


def _require_fields(data: Mapping[str, object], fields: Iterable[str], context: str) -> None:
    missing = [field for field in fields if field not in data]
    if missing:
        raise ConfigError(f"{context} is missing required field(s): {', '.join(missing)}")


def _finite(data: Mapping[str, object], field: str, *, positive: bool = False) -> float:
    value = data.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RuntimeError(f"Benchmark result field '{field}' must be finite")
    if positive and value <= 0:
        raise RuntimeError(f"Benchmark result field '{field}' must be greater than zero")
    return float(value)


def _integer(data: Mapping[str, object], field: str) -> int:
    value = data.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"Benchmark result field '{field}' must be a non-negative integer")
    return value


def _sum(rows: Sequence[Mapping[str, object]], field: str) -> int:
    return sum(int(row[field]) for row in rows)


def _is_sequence(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))
