"""Per-frame control for one YAML-selected Phase 1A person tracker."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

import cv2
import numpy as np
from ultralytics.trackers.bot_sort import BOTSORT
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.trackers.deep_oc_sort import DeepOCSORT
from ultralytics.trackers.track_tracker import TRACKTRACK
from ultralytics.trackers.utils.reid import ReID

from uav_tracking.person_search.config import ExperimentConfig, TrackerConfig
from uav_tracking.person_search.detector import PERSON_CLASS_ID, PersonDetection, PersonDetector
from uav_tracking.person_search.frame_source import open_frame_source
from uav_tracking.person_search.result_writer import (
    ExperimentDataWriter,
    TrackedVideoWriter,
    experiment_output_directory,
)


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class PersonTrack:
    """One active person track with a temporary tracker ID."""

    bbox_xyxy: tuple[float, float, float, float]
    track_id: int
    confidence: float
    detection_index: int
    class_id: int = PERSON_CLASS_ID

    def __post_init__(self) -> None:
        if self.track_id < 1:
            raise ValueError("PersonTrack track_id must be positive")
        if self.class_id != PERSON_CLASS_ID:
            raise ValueError("PersonTrack class_id must be 0")
        if self.detection_index < 0:
            raise ValueError("PersonTrack detection_index must be non-negative")


@dataclass(frozen=True)
class ExperimentResult:
    """Minimal result of one completed tracked-video experiment."""

    output_path: Path | None
    frames_written: int
    fps: float
    frame_size: tuple[int, int]


class _Detector(Protocol):
    def detect(self, frame: np.ndarray) -> list[PersonDetection]:
        """Detect people in one frame."""


class _Tracker(Protocol):
    def update(self, results: object, img: np.ndarray | None = None, **kwargs: object) -> np.ndarray:
        """Update tracks for one frame."""


class _Writer(Protocol):
    path: Path | None

    def write(
        self,
        frame: np.ndarray,
        detections: Sequence[PersonDetection],
        tracks: Sequence[PersonTrack],
    ) -> None:
        """Write one annotated frame."""

    def close(self) -> None:
        """Release the output video."""


class _DataWriter(Protocol):
    def log_start(self, metadata: dict[str, object]) -> None:
        """Log experiment inputs."""

    def record_frame(
        self,
        *,
        frame_index: int,
        source_frame_index: int,
        timestamp_seconds: float,
        detections: Sequence[PersonDetection],
        tracks: Sequence[PersonTrack],
        untracked_detection_count: int,
        processing_time_ms: float,
    ) -> None:
        """Record one processed frame."""

    def log_tracker_runtime(self, runtime: dict[str, object]) -> None:
        """Log the initialized Tracker runtime."""

    def finalize(
        self, metadata: dict[str, object], *, warmup_frames: int, output_fps: float
    ) -> dict[str, object]:
        """Write final lifecycle and summary outputs."""

    def log_failure(self) -> None:
        """Log the active exception."""

    def close(self) -> None:
        """Close experiment data outputs."""


class _MetricsOnlyVideoWriter:
    """Create an experiment directory without encoding an annotated video."""

    path: None = None

    def __init__(self, output_directory: Path, fps: float, frame_size: tuple[int, int]) -> None:
        width, height = frame_size
        if fps <= 0:
            raise ValueError("fps must be greater than zero")
        if width <= 0 or height <= 0:
            raise ValueError("frame_size dimensions must be greater than zero")
        output_directory.mkdir(parents=True, exist_ok=False)
        self._closed = False

    def write(
        self,
        frame: np.ndarray,
        detections: Sequence[PersonDetection],
        tracks: Sequence[PersonTrack],
    ) -> None:
        """Accept one processed frame without drawing or encoding it."""

        if self._closed:
            raise RuntimeError("Cannot write to a closed metrics-only writer")

    def close(self) -> None:
        """Mark the writer closed; repeated calls are harmless."""

        self._closed = True


DetectorFactory = Callable[[ExperimentConfig], _Detector]
TrackerFactory = Callable[[TrackerConfig], _Tracker]
WriterFactory = Callable[[Path, float, tuple[int, int]], _Writer]
DataWriterFactory = Callable[[Path], _DataWriter]
CaptureFactory = Callable[[str], Any]


class PersonTrackingExperiment:
    """Run one video through PersonDetector and one YAML-selected tracker."""

    def __init__(
        self,
        config: ExperimentConfig,
        experiment_name: str,
        tracker_config: TrackerConfig,
        *,
        detector_factory: DetectorFactory | None = None,
        tracker_factory: TrackerFactory | None = None,
        writer_factory: WriterFactory | None = None,
        data_writer_factory: DataWriterFactory | None = None,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        if not any(item.path == tracker_config.path for item in config.trackers):
            raise ValueError("tracker_config must be listed in the experiment configuration")
        self._config = config
        self._experiment_name = experiment_name
        self._tracker_config = tracker_config
        self._detector_factory = detector_factory or PersonDetector
        self._tracker_factory = tracker_factory or _create_tracker
        self._writer_factory = writer_factory
        self._data_writer_factory = data_writer_factory or ExperimentDataWriter
        self._capture_factory = capture_factory or cv2.VideoCapture

    def run(self) -> ExperimentResult:
        """Process the configured video sequentially and write one tracked MP4."""

        output_directory = experiment_output_directory(self._config.project_root, self._experiment_name)
        if output_directory.exists():
            raise FileExistsError(f"Experiment output directory already exists: {output_directory}")

        capture = open_frame_source(
            self._config.source, self._config.source_fps, self._capture_factory
        )
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(f"Unable to open input video: {self._config.source}")
        try:
            source_fps, frame_size = _video_metadata(capture)
            output_fps = source_fps / self._config.inference.vid_stride
            writer_factory = self._writer_factory or (
                TrackedVideoWriter if self._config.runtime.save_video else _MetricsOnlyVideoWriter
            )
            writer = writer_factory(output_directory, output_fps, frame_size)
            try:
                data_writer = self._data_writer_factory(output_directory)
                metadata = _experiment_metadata(
                    self._config,
                    self._experiment_name,
                    self._tracker_config,
                    writer.path,
                    source_fps,
                    output_fps,
                    frame_size,
                )
                try:
                    data_writer.log_start(metadata)
                    detector = self._detector_factory(self._config)
                    tracker = self._tracker_factory(self._tracker_config)
                    tracker_runtime = _tracker_runtime_metadata(tracker, self._tracker_config)
                    metadata["tracker_runtime"] = tracker_runtime
                    data_writer.log_tracker_runtime(tracker_runtime)
                    frames_written = self._process_frames(
                        capture, detector, tracker, writer, data_writer, source_fps
                    )
                    data_writer.finalize(
                        metadata,
                        warmup_frames=self._config.runtime.warmup_frames,
                        output_fps=output_fps,
                    )
                except Exception:
                    data_writer.log_failure()
                    raise
                finally:
                    data_writer.close()
            finally:
                writer.close()
        finally:
            capture.release()

        return ExperimentResult(writer.path, frames_written, output_fps, frame_size)

    def _process_frames(
        self,
        capture: Any,
        detector: _Detector,
        tracker: _Tracker,
        writer: _Writer,
        data_writer: _DataWriter,
        source_fps: float,
    ) -> int:
        frames_written = 0
        source_index = 0
        stride = self._config.inference.vid_stride
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if source_index % stride == 0:
                started_at = time.perf_counter()
                detections = detector.detect(frame)
                tracked = tracker.update(_DetectionBatch.from_detections(detections), img=frame)
                tracks = _person_tracks(tracked)
                writer.write(frame, detections, tracks)
                processing_time_ms = (time.perf_counter() - started_at) * 1000.0
                data_writer.record_frame(
                    frame_index=frames_written,
                    source_frame_index=int(
                        getattr(capture, "source_frame_index", source_index)
                    ),
                    timestamp_seconds=source_index / source_fps,
                    detections=detections,
                    tracks=tracks,
                    untracked_detection_count=_untracked_detection_count(len(detections), tracks),
                    processing_time_ms=processing_time_ms,
                )
                frames_written += 1
                if frames_written % 50 == 0:
                    LOGGER.info("[PERSON] processed %d frames", frames_written)
            source_index += 1
        return frames_written


def _experiment_metadata(
    config: ExperimentConfig,
    experiment_name: str,
    tracker: TrackerConfig,
    output_path: Path | None,
    source_fps: float,
    output_fps: float,
    frame_size: tuple[int, int],
) -> dict[str, object]:
    width, height = frame_size
    return {
        "experiment_name": experiment_name,
        "experiment_config": str(config.config_path),
        "source_video": str(config.source),
        "source_kind": "image_sequence" if config.source.is_dir() else "video",
        "source_fps_origin": "configured" if config.source.is_dir() else "embedded",
        "model": str(config.model),
        "tracker_name": tracker.name,
        "tracker_config": str(tracker.path),
        "tracker_type": tracker.tracker_type,
        "tracker_with_reid": tracker.with_reid,
        "tracker_parameters": dict(tracker.parameters),
        "inference": {
            "classes": list(config.inference.classes),
            "imgsz": config.inference.imgsz,
            "conf": config.inference.conf,
            "iou": config.inference.iou,
            "max_det": config.inference.max_det,
            "device": config.inference.device,
            "half": config.inference.half,
        },
        "source_fps": source_fps,
        "output_fps": output_fps,
        "frame_width": width,
        "frame_height": height,
        "vid_stride": config.inference.vid_stride,
        "save_video": config.runtime.save_video,
        "save_csv": config.runtime.save_csv,
        "output_video": str(output_path) if output_path is not None else None,
    }


class _DetectionBatch:
    """Minimal Results-like detection batch consumed by Ultralytics trackers."""

    def __init__(self, xyxy: np.ndarray, confidence: np.ndarray, class_ids: np.ndarray) -> None:
        self.xyxy = np.asarray(xyxy, dtype=np.float32).reshape((-1, 4))
        self.conf = np.asarray(confidence, dtype=np.float32).reshape((-1,))
        self.cls = np.asarray(class_ids, dtype=np.float32).reshape((-1,))

    @classmethod
    def from_detections(cls, detections: Sequence[PersonDetection]) -> _DetectionBatch:
        return cls(
            np.asarray([item.bbox_xyxy for item in detections], dtype=np.float32),
            np.asarray([item.confidence for item in detections], dtype=np.float32),
            np.asarray([item.class_id for item in detections], dtype=np.float32),
        )

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, index: object) -> _DetectionBatch:
        return _DetectionBatch(self.xyxy[index], self.conf[index], self.cls[index])

    @property
    def xywh(self) -> np.ndarray:
        converted = self.xyxy.copy()
        converted[:, 0] = (self.xyxy[:, 0] + self.xyxy[:, 2]) / 2
        converted[:, 1] = (self.xyxy[:, 1] + self.xyxy[:, 3]) / 2
        converted[:, 2] = self.xyxy[:, 2] - self.xyxy[:, 0]
        converted[:, 3] = self.xyxy[:, 3] - self.xyxy[:, 1]
        return converted


def select_tracker_config(config: ExperimentConfig, tracker_path: str | Path) -> TrackerConfig:
    """Select one of the experiment's validated Tracker YAML files by path."""

    path = Path(tracker_path).expanduser()
    resolved = (config.project_root / path).resolve() if not path.is_absolute() else path.resolve()
    matches = [item for item in config.trackers if item.path == resolved]
    if len(matches) != 1:
        raise ValueError(f"Tracker YAML is not listed in the experiment config: {resolved}")
    return matches[0]


def _create_tracker(config: TrackerConfig) -> _Tracker:
    arguments = SimpleNamespace(**dict(config.parameters))
    if config.tracker_type == "botsort":
        if config.with_reid and str(config.parameters["model"]).casefold() == "auto":
            raise ValueError("BoT-SORT ReID requires an explicit model with this detector interface")
        if config.with_reid:
            model = str(arguments.model)
            device = str(getattr(arguments, "reid_device", "cuda:0"))
            arguments.with_reid = False
            tracker = BOTSORT(arguments)
            arguments.with_reid = True
            tracker.encoder = ReID(model, device=device)
            return tracker
        return BOTSORT(arguments)
    if config.tracker_type == "bytetrack":
        if config.with_reid:
            raise ValueError("ByteTrack does not support Tracker ReID")
        return BYTETracker(arguments)
    if config.tracker_type == "deepocsort":
        if config.with_reid and str(config.parameters["model"]).casefold() == "auto":
            raise ValueError("Deep OC-SORT ReID requires an explicit model with this detector interface")
        if config.with_reid:
            model = str(arguments.model)
            device = str(getattr(arguments, "reid_device", "cuda:0"))
            arguments.with_reid = False
            tracker = DeepOCSORT(arguments)
            arguments.with_reid = True
            tracker.encoder = ReID(model, device=device)
            return tracker
        return DeepOCSORT(arguments)
    if config.tracker_type == "tracktrack":
        if config.with_reid and str(config.parameters["model"]).casefold() == "auto":
            raise ValueError("TrackTrack ReID requires an explicit model with this detector interface")
        if config.with_reid:
            model = str(arguments.model)
            device = str(getattr(arguments, "reid_device", "cuda:0"))
            arguments.with_reid = False
            tracker = TRACKTRACK(arguments)
            arguments.with_reid = True
            tracker.encoder = ReID(model, device=device)
            return tracker
        return TRACKTRACK(arguments)
    raise ValueError(f"Unsupported tracker for the current incremental phase: {config.tracker_type}")


def _tracker_runtime_metadata(tracker: _Tracker, config: TrackerConfig) -> dict[str, object]:
    runtime: dict[str, object] = {"reid_enabled": config.with_reid}
    if not config.with_reid:
        return runtime
    encoder = getattr(tracker, "encoder", None)
    model = getattr(encoder, "model", None)
    backend = getattr(model, "backend", None)
    session = getattr(backend, "session", None)
    runtime.update(
        {
            "reid_model": str(config.parameters["model"]),
            "reid_device": str(getattr(encoder, "device", "unknown")),
            "execution_providers": session.get_providers() if session is not None else [],
        }
    )
    return runtime


def _video_metadata(capture: Any) -> tuple[float, tuple[int, int]]:
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if not np.isfinite(fps) or fps <= 0 or width <= 0 or height <= 0:
        raise RuntimeError("Input video has invalid FPS or frame dimensions")
    return fps, (width, height)


def _person_tracks(output: object) -> list[PersonTrack]:
    rows = np.asarray(output, dtype=np.float32)
    if rows.size == 0:
        return []
    if rows.ndim == 1:
        rows = rows.reshape((1, -1))
    if rows.ndim != 2 or rows.shape[1] < 8:
        raise ValueError(
            "Tracker output must contain bbox, track ID, confidence, class ID, and detection index"
        )

    tracks = []
    for row in rows:
        class_id = int(row[6])
        if class_id == PERSON_CLASS_ID:
            tracks.append(
                PersonTrack(
                    bbox_xyxy=tuple(float(value) for value in row[:4]),
                    track_id=int(row[4]),
                    confidence=float(row[5]),
                    detection_index=int(row[7]),
                    class_id=class_id,
                )
            )
    return tracks


def _untracked_detection_count(detection_count: int, tracks: Sequence[PersonTrack]) -> int:
    matched_indices = {
        track.detection_index for track in tracks if track.detection_index < detection_count
    }
    return detection_count - len(matched_indices)
