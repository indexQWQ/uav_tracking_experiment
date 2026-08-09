"""Load and validate Phase 1A person tracking experiment configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml


DEFAULT_CONFIG_PATH = Path("configs/experiments/baseline.yaml")
EXPECTED_TRACKER_COUNT = 7


class ConfigError(ValueError):
    """Raised when an experiment or tracker configuration is invalid."""


@dataclass(frozen=True)
class InferenceConfig:
    """Validated detector inference settings for the person benchmark."""

    classes: tuple[int, ...]
    imgsz: int
    conf: float
    iou: float
    max_det: int
    device: str
    half: bool
    vid_stride: int


@dataclass(frozen=True)
class RuntimeConfig:
    """Validated non-inference runtime settings for the benchmark."""

    warmup_frames: int
    trajectory_length: int
    save_video: bool
    save_csv: bool


@dataclass(frozen=True)
class TrackerConfig:
    """A validated tracker YAML and its resolved location."""

    path: Path
    tracker_type: str
    with_reid: bool
    parameters: Mapping[str, object]

    @property
    def name(self) -> str:
        """Return the tracker configuration filename without its suffix."""

        return self.path.stem


@dataclass(frozen=True)
class ExperimentConfig:
    """Fully resolved and validated Phase 1A experiment configuration."""

    config_path: Path
    project_root: Path
    source: Path
    source_fps: float | None
    model: Path
    inference: InferenceConfig
    runtime: RuntimeConfig
    trackers: tuple[TrackerConfig, ...]


def load_experiment_config(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    *,
    project_root: str | Path | None = None,
) -> ExperimentConfig:
    """Load an experiment YAML, resolve project paths, and validate its contents."""

    root = _resolve_project_root(project_root)
    resolved_config = _resolve_path(config_path, root, "Experiment config")
    data = _load_yaml_mapping(resolved_config, "Experiment config")
    _require_keys(data, ("source", "model", "inference", "runtime", "trackers"), "Experiment config")

    source = _resolve_required_source(data["source"], root)
    source_fps = _parse_source_fps(data.get("source_fps"), source)
    model = _resolve_required_file(data["model"], root, "Model")
    inference = _parse_inference(data["inference"])
    runtime = _parse_runtime(data["runtime"])
    trackers = _parse_trackers(data["trackers"], root)

    return ExperimentConfig(
        config_path=resolved_config,
        project_root=root,
        source=source,
        source_fps=source_fps,
        model=model,
        inference=inference,
        runtime=runtime,
        trackers=trackers,
    )


def load_tracker_config(path: str | Path, *, project_root: str | Path | None = None) -> TrackerConfig:
    """Load and validate one tracker YAML using project-root-relative paths."""

    root = _resolve_project_root(project_root)
    resolved_path = _resolve_required_file(path, root, "Tracker config")
    data = _load_yaml_mapping(resolved_path, "Tracker config")
    required = (
        "tracker_type",
        "track_high_thresh",
        "track_low_thresh",
        "new_track_thresh",
        "track_buffer",
        "match_thresh",
    )
    _require_keys(data, required, f"Tracker config '{resolved_path}'")

    tracker_type = _require_nonempty_string(data["tracker_type"], "tracker_type", resolved_path)
    for field in ("track_high_thresh", "track_low_thresh", "new_track_thresh", "match_thresh"):
        _require_probability(data[field], field, resolved_path)
    _require_integer(data["track_buffer"], "track_buffer", minimum=1, context=resolved_path)

    with_reid = data.get("with_reid", False)
    if not isinstance(with_reid, bool):
        raise ConfigError(f"Tracker config '{resolved_path}': 'with_reid' must be a boolean")
    if "fuse_score" in data and not isinstance(data["fuse_score"], bool):
        raise ConfigError(f"Tracker config '{resolved_path}': 'fuse_score' must be a boolean")
    parameters = dict(data)
    if with_reid:
        reid_model = _require_nonempty_string(data.get("model"), "model", resolved_path)
        if "reid_device" in data:
            _require_nonempty_string(data["reid_device"], "reid_device", resolved_path)
        if reid_model.casefold() != "auto":
            parameters["model"] = str(_resolve_required_file(reid_model, root, "Tracker ReID model"))

    return TrackerConfig(
        path=resolved_path,
        tracker_type=tracker_type,
        with_reid=with_reid,
        parameters=MappingProxyType(parameters),
    )


def _resolve_project_root(project_root: str | Path | None) -> Path:
    if project_root is None:
        return Path(__file__).resolve().parents[3]
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise ConfigError(f"Project root does not exist or is not a directory: {root}")
    return root


def _resolve_path(value: object, root: Path, label: str) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ConfigError(f"{label} path must be a non-empty string or Path")
    path = Path(value).expanduser()
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def _resolve_required_file(value: object, root: Path, label: str) -> Path:
    path = _resolve_path(value, root, label)
    if not path.is_file():
        raise ConfigError(f"{label} does not exist or is not a file: {path}")
    return path


def _resolve_required_source(value: object, root: Path) -> Path:
    path = _resolve_path(value, root, "Input source")
    if not path.is_file() and not path.is_dir():
        raise ConfigError(f"Input source does not exist: {path}")
    return path


def _parse_source_fps(value: object, source: Path) -> float | None:
    if source.is_file():
        if value is not None:
            raise ConfigError("source_fps is only allowed for image sequence directories")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ConfigError("Image sequence source requires source_fps greater than zero")
    return float(value)


def _load_yaml_mapping(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"{label} does not exist or is not a file: {path}")
    try:
        with path.open("r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"Unable to read {label.lower()} '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{label} '{path}' must contain a YAML mapping at its root")
    return data


def _parse_inference(value: object) -> InferenceConfig:
    data = _require_mapping(value, "inference")
    fields = ("classes", "imgsz", "conf", "iou", "max_det", "device", "half", "vid_stride")
    _require_keys(data, fields, "inference")

    classes = data["classes"]
    class_values = list(classes) if _is_sequence(classes) else []
    valid_person_class = (
        len(class_values) == 1
        and isinstance(class_values[0], int)
        and not isinstance(class_values[0], bool)
        and class_values[0] == 0
    )
    if not valid_person_class:
        raise ConfigError("inference.classes must be exactly [0] for the Phase 1A person benchmark")
    imgsz = _require_integer(data["imgsz"], "imgsz", minimum=1, context="inference")
    conf = _require_probability(data["conf"], "conf", "inference")
    iou = _require_probability(data["iou"], "iou", "inference")
    max_det = _require_integer(data["max_det"], "max_det", minimum=1, context="inference")
    device = _require_nonempty_string(data["device"], "device", "inference")
    half = _require_boolean(data["half"], "half", "inference")
    vid_stride = _require_integer(data["vid_stride"], "vid_stride", minimum=1, context="inference")
    return InferenceConfig((0,), imgsz, conf, iou, max_det, device, half, vid_stride)


def _parse_runtime(value: object) -> RuntimeConfig:
    data = _require_mapping(value, "runtime")
    fields = ("warmup_frames", "trajectory_length", "save_video", "save_csv")
    _require_keys(data, fields, "runtime")
    warmup = _require_integer(data["warmup_frames"], "warmup_frames", minimum=0, context="runtime")
    trajectory = _require_integer(
        data["trajectory_length"], "trajectory_length", minimum=1, context="runtime"
    )
    save_video = _require_boolean(data["save_video"], "save_video", "runtime")
    save_csv = _require_boolean(data["save_csv"], "save_csv", "runtime")
    return RuntimeConfig(warmup, trajectory, save_video, save_csv)


def _parse_trackers(value: object, root: Path) -> tuple[TrackerConfig, ...]:
    if not _is_sequence(value):
        raise ConfigError("trackers must be a YAML list of tracker config paths")
    if len(value) != EXPECTED_TRACKER_COUNT:
        raise ConfigError(f"trackers must contain exactly {EXPECTED_TRACKER_COUNT} config paths")

    paths = [_resolve_path(item, root, "Tracker config") for item in value]
    normalized = [str(path).casefold() for path in paths]
    if len(set(normalized)) != len(normalized):
        raise ConfigError("trackers must contain seven unique config paths; duplicate path found")
    return tuple(load_tracker_config(path, project_root=root) for path in paths)


def _require_mapping(value: object, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"'{field}' must be a YAML mapping")
    return value


def _require_keys(data: Mapping[str, Any], fields: Sequence[str], context: str) -> None:
    missing = [field for field in fields if field not in data]
    if missing:
        raise ConfigError(f"{context} is missing required field(s): {', '.join(missing)}")


def _require_integer(value: object, field: str, *, minimum: int, context: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{context}: '{field}' must be an integer >= {minimum}")
    return value


def _require_probability(value: object, field: str, context: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
        raise ConfigError(f"{context}: '{field}' must be a number between 0 and 1")
    return float(value)


def _require_nonempty_string(value: object, field: str, context: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{context}: '{field}' must be a non-empty string")
    return value


def _require_boolean(value: object, field: str, context: object) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{context}: '{field}' must be a boolean")
    return value


def _is_sequence(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))
