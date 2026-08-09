"""Write Phase 1A person tracking video and reproducible run data."""

from __future__ import annotations

import csv
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

import cv2
import numpy as np


class TrackedPerson(Protocol):
    """Structural type required for drawing a tracked person."""

    bbox_xyxy: tuple[float, float, float, float]
    track_id: int


class DetectedPerson(Protocol):
    """Structural type required for drawing a person detection."""

    bbox_xyxy: tuple[float, float, float, float]
    confidence: float


class RecordedPersonDetection(DetectedPerson, Protocol):
    """Structural type required for recording one person detection."""

    class_id: int


class RecordedPersonTrack(TrackedPerson, Protocol):
    """Structural type required for recording one active person track."""

    confidence: float
    class_id: int


@dataclass
class _TrackLifecycle:
    class_id: int
    first_frame: int
    last_frame: int
    observed_frames: int = 1

    def observe(self, frame_index: int, class_id: int) -> None:
        if class_id != self.class_id:
            raise ValueError("A Track ID cannot change class_id during one experiment")
        self.last_frame = frame_index
        self.observed_frames += 1


class ExperimentDataWriter:
    """Write track rows, lifecycle summaries, run summary, and a dedicated log."""

    TRACK_FIELDS = (
        "frame_index",
        "source_frame_index",
        "timestamp_seconds",
        "track_id",
        "class_id",
        "confidence",
        "x1",
        "y1",
        "x2",
        "y2",
    )
    DETECTION_FIELDS = (
        "frame_index",
        "source_frame_index",
        "timestamp_seconds",
        "class_id",
        "confidence",
        "x1",
        "y1",
        "x2",
        "y2",
    )
    LIFECYCLE_FIELDS = (
        "track_id",
        "class_id",
        "first_frame",
        "last_frame",
        "observed_frames",
        "lifespan_frames",
        "lifespan_seconds",
    )
    DIAGNOSTIC_FIELDS = (
        "frame_index",
        "source_frame_index",
        "timestamp_seconds",
        "detection_count",
        "tracked_count",
        "untracked_detection_count",
    )
    VIDEO_TIMING_SCOPE = "person_detector+selected_tracker+tracked_video_writer"
    METRICS_TIMING_SCOPE = "person_detector+selected_tracker"

    def __init__(self, output_directory: Path) -> None:
        if not output_directory.is_dir():
            raise FileNotFoundError(f"Experiment output directory does not exist: {output_directory}")

        self.output_directory = output_directory
        self.detections_path = output_directory / "detections.csv"
        self.tracks_path = output_directory / "tracks.csv"
        self.diagnostics_path = output_directory / "frame_diagnostics.csv"
        self.lifecycle_path = output_directory / "track_lifecycle.csv"
        self.summary_path = output_directory / "summary.json"
        self.log_path = output_directory / "run.log"
        self._closed = False
        self._finalized = False
        self._lifecycles: dict[int, _TrackLifecycle] = {}
        self._processing_times_ms: list[float] = []
        self._max_concurrent_tracks = 0

        self._detections_stream: IO[str] = self.detections_path.open(
            "x", encoding="utf-8", newline=""
        )
        self._detections_writer = csv.DictWriter(
            self._detections_stream, fieldnames=self.DETECTION_FIELDS
        )
        self._detections_writer.writeheader()
        self._tracks_stream: IO[str] = self.tracks_path.open("x", encoding="utf-8", newline="")
        self._tracks_writer = csv.DictWriter(self._tracks_stream, fieldnames=self.TRACK_FIELDS)
        self._tracks_writer.writeheader()
        self._diagnostics_stream: IO[str] = self.diagnostics_path.open(
            "x", encoding="utf-8", newline=""
        )
        self._diagnostics_writer = csv.DictWriter(
            self._diagnostics_stream, fieldnames=self.DIAGNOSTIC_FIELDS
        )
        self._diagnostics_writer.writeheader()
        self._logger = _run_logger(self.log_path, id(self))

    def log_start(self, metadata: Mapping[str, object]) -> None:
        """Record the immutable inputs of this experiment in ``run.log``."""

        self._ensure_open()
        self._logger.info(
            "[PERSON] experiment started name=%s source=%s model=%s tracker=%s",
            metadata["experiment_name"],
            metadata["source_video"],
            metadata["model"],
            metadata["tracker_name"],
        )

    def record_frame(
        self,
        *,
        frame_index: int,
        source_frame_index: int,
        timestamp_seconds: float,
        detections: Sequence[RecordedPersonDetection],
        tracks: Sequence[RecordedPersonTrack],
        untracked_detection_count: int,
        processing_time_ms: float,
    ) -> None:
        """Record all active tracks and the measured processing time for one frame."""

        self._ensure_open()
        if self._finalized:
            raise RuntimeError("Cannot record a frame after experiment data is finalized")
        if frame_index < 0 or source_frame_index < 0 or timestamp_seconds < 0:
            raise ValueError("Frame indices and timestamp_seconds must be non-negative")
        if not np.isfinite(processing_time_ms) or processing_time_ms < 0:
            raise ValueError("processing_time_ms must be a finite non-negative number")
        if not 0 <= untracked_detection_count <= len(detections):
            raise ValueError(
                "untracked_detection_count must be between zero and detection_count"
            )

        self._processing_times_ms.append(float(processing_time_ms))
        self._max_concurrent_tracks = max(self._max_concurrent_tracks, len(tracks))
        self._diagnostics_writer.writerow(
            {
                "frame_index": frame_index,
                "source_frame_index": source_frame_index,
                "timestamp_seconds": _rounded(timestamp_seconds),
                "detection_count": len(detections),
                "tracked_count": len(tracks),
                "untracked_detection_count": untracked_detection_count,
            }
        )
        for detection in detections:
            self._record_detection(
                frame_index, source_frame_index, timestamp_seconds, detection
            )
        for track in tracks:
            self._record_track(frame_index, source_frame_index, timestamp_seconds, track)
        if (frame_index + 1) % 50 == 0:
            self._logger.info("[PERSON] processed %d output frames", frame_index + 1)

    def log_tracker_runtime(self, runtime: Mapping[str, object]) -> None:
        """Record the actual Tracker ReID device and execution providers."""

        self._ensure_open()
        self._logger.info(
            "[PERSON] tracker initialized reid=%s model=%s device=%s providers=%s",
            runtime["reid_enabled"],
            runtime.get("reid_model", "none"),
            runtime.get("reid_device", "none"),
            runtime.get("execution_providers", []),
        )

    def finalize(
        self,
        metadata: Mapping[str, object],
        *,
        warmup_frames: int,
        output_fps: float,
    ) -> dict[str, object]:
        """Write lifecycle and summary files, returning the serialized summary."""

        self._ensure_open()
        if self._finalized:
            raise RuntimeError("Experiment data has already been finalized")
        if warmup_frames < 0:
            raise ValueError("warmup_frames must be non-negative")
        if output_fps <= 0:
            raise ValueError("output_fps must be greater than zero")

        self._detections_stream.flush()
        self._tracks_stream.flush()
        self._diagnostics_stream.flush()
        self._write_lifecycles(output_fps)
        summary = self._build_summary(metadata, warmup_frames, output_fps)
        with self.summary_path.open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        self._finalized = True
        self._logger.info(
            "[PERSON] experiment completed frames=%d fps=%.3f unique_track_ids=%d "
            "max_concurrent_tracks=%d",
            len(self._processing_times_ms),
            summary["fps"],
            summary["unique_track_ids"],
            summary["max_concurrent_tracks"],
        )
        return summary

    def log_failure(self) -> None:
        """Record the active exception in ``run.log``."""

        if not self._closed:
            self._logger.exception("[PERSON] experiment failed")

    def close(self) -> None:
        """Close CSV and log handles; repeated calls are harmless."""

        if self._closed:
            return
        self._detections_stream.close()
        self._tracks_stream.close()
        self._diagnostics_stream.close()
        for handler in tuple(self._logger.handlers):
            handler.close()
            self._logger.removeHandler(handler)
        self._closed = True

    def _record_track(
        self,
        frame_index: int,
        source_frame_index: int,
        timestamp_seconds: float,
        track: RecordedPersonTrack,
    ) -> None:
        x1, y1, x2, y2 = (float(value) for value in track.bbox_xyxy)
        self._tracks_writer.writerow(
            {
                "frame_index": frame_index,
                "source_frame_index": source_frame_index,
                "timestamp_seconds": _rounded(timestamp_seconds),
                "track_id": int(track.track_id),
                "class_id": int(track.class_id),
                "confidence": _rounded(track.confidence),
                "x1": _rounded(x1),
                "y1": _rounded(y1),
                "x2": _rounded(x2),
                "y2": _rounded(y2),
            }
        )
        lifecycle = self._lifecycles.get(track.track_id)
        if lifecycle is None:
            self._lifecycles[track.track_id] = _TrackLifecycle(
                class_id=int(track.class_id),
                first_frame=frame_index,
                last_frame=frame_index,
            )
        else:
            lifecycle.observe(frame_index, int(track.class_id))

    def _record_detection(
        self,
        frame_index: int,
        source_frame_index: int,
        timestamp_seconds: float,
        detection: RecordedPersonDetection,
    ) -> None:
        x1, y1, x2, y2 = (float(value) for value in detection.bbox_xyxy)
        self._detections_writer.writerow(
            {
                "frame_index": frame_index,
                "source_frame_index": source_frame_index,
                "timestamp_seconds": _rounded(timestamp_seconds),
                "class_id": int(detection.class_id),
                "confidence": _rounded(detection.confidence),
                "x1": _rounded(x1),
                "y1": _rounded(y1),
                "x2": _rounded(x2),
                "y2": _rounded(y2),
            }
        )

    def _write_lifecycles(self, output_fps: float) -> None:
        with self.lifecycle_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.LIFECYCLE_FIELDS)
            writer.writeheader()
            for track_id, item in sorted(self._lifecycles.items()):
                lifespan_frames = item.last_frame - item.first_frame + 1
                writer.writerow(
                    {
                        "track_id": track_id,
                        "class_id": item.class_id,
                        "first_frame": item.first_frame,
                        "last_frame": item.last_frame,
                        "observed_frames": item.observed_frames,
                        "lifespan_frames": lifespan_frames,
                        "lifespan_seconds": _rounded(lifespan_frames / output_fps),
                    }
                )

    def _build_summary(
        self, metadata: Mapping[str, object], warmup_frames: int, output_fps: float
    ) -> dict[str, object]:
        excluded = min(warmup_frames, len(self._processing_times_ms))
        measured = self._processing_times_ms[excluded:]
        measured_seconds = sum(measured) / 1000.0
        measured_fps = len(measured) / measured_seconds if measured_seconds > 0 else 0.0
        lifespan_values = [
            item.last_frame - item.first_frame + 1 for item in self._lifecycles.values()
        ]
        lifespan_seconds = [value / output_fps for value in lifespan_values]
        return {
            "schema_version": 1,
            **dict(metadata),
            "timing_scope": (
                self.VIDEO_TIMING_SCOPE
                if metadata.get("save_video", True)
                else self.METRICS_TIMING_SCOPE
            ),
            "frames_processed": len(self._processing_times_ms),
            "warmup_frames_excluded": excluded,
            "fps": _rounded(measured_fps),
            "frame_processing_time_ms": _distribution(self._processing_times_ms),
            "unique_track_ids": len(self._lifecycles),
            "max_concurrent_tracks": self._max_concurrent_tracks,
            "track_lifespan_frames": _distribution(lifespan_values, include_values=False),
            "track_lifespan_seconds": _distribution(lifespan_seconds, include_values=False),
        }

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("ExperimentDataWriter is closed")


def _run_logger(log_path: Path, instance_id: int) -> logging.Logger:
    logger = logging.getLogger(f"{__name__}.experiment_run.{instance_id}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.FileHandler(log_path, mode="x", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def _distribution(values: Sequence[float | int], *, include_values: bool = True) -> dict[str, object]:
    numeric = np.asarray(values, dtype=np.float64)
    result: dict[str, object] = {
        "min": _rounded(float(numeric.min())) if numeric.size else None,
        "max": _rounded(float(numeric.max())) if numeric.size else None,
        "mean": _rounded(float(numeric.mean())) if numeric.size else None,
        "median": _rounded(float(np.median(numeric))) if numeric.size else None,
        "p95": _rounded(float(np.percentile(numeric, 95))) if numeric.size else None,
    }
    if include_values:
        result["values"] = [_rounded(value) for value in values]
    return result


def _rounded(value: float | int) -> float:
    return round(float(value), 6)


def experiment_output_directory(project_root: Path, experiment_name: str) -> Path:
    """Return a safe person experiment directory below ``outputs/person``."""

    if not experiment_name or Path(experiment_name).name != experiment_name:
        raise ValueError("experiment_name must be one non-empty path component")
    if experiment_name in {".", ".."}:
        raise ValueError("experiment_name cannot be '.' or '..'")
    return project_root / "outputs" / "person" / experiment_name


class TrackedVideoWriter:
    """Create a new experiment directory and write only ``tracked.mp4``."""

    def __init__(self, output_directory: Path, fps: float, frame_size: tuple[int, int]) -> None:
        width, height = frame_size
        if fps <= 0:
            raise ValueError("fps must be greater than zero")
        if width <= 0 or height <= 0:
            raise ValueError("frame_size dimensions must be greater than zero")

        self.output_directory = output_directory
        self.path = output_directory / "tracked.mp4"
        self.fps = float(fps)
        self.frame_size = (int(width), int(height))
        self._closed = False

        output_directory.mkdir(parents=True, exist_ok=False)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._writer = cv2.VideoWriter(str(self.path), fourcc, self.fps, self.frame_size)
        if not self._writer.isOpened():
            self._writer.release()
            self._closed = True
            raise RuntimeError(f"Unable to create tracked video: {self.path}")

    def write(
        self,
        frame: np.ndarray,
        detections: Sequence[DetectedPerson],
        tracks: Sequence[TrackedPerson],
    ) -> None:
        """Draw yellow detections and green confirmed tracks, then write one frame."""

        if self._closed:
            raise RuntimeError("Cannot write to a closed TrackedVideoWriter")
        width, height = self.frame_size
        if frame.dtype != np.uint8 or frame.shape != (height, width, 3):
            raise ValueError(f"frame must be uint8 with shape ({height}, {width}, 3)")

        annotated = frame.copy()
        for detection in detections:
            _draw_detection(annotated, detection)
        for track in tracks:
            _draw_track(annotated, track)
        self._writer.write(annotated)

    def close(self) -> None:
        """Release the underlying OpenCV writer; repeated calls are harmless."""

        if not self._closed:
            self._writer.release()
            self._closed = True

    def __enter__(self) -> TrackedVideoWriter:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


def _draw_track(frame: np.ndarray, track: TrackedPerson) -> None:
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = (_clip_coordinate(value) for value in track.bbox_xyxy)
    x1, x2 = sorted((max(0, min(width - 1, x1)), max(0, min(width - 1, x2))))
    y1, y2 = sorted((max(0, min(height - 1, y1)), max(0, min(height - 1, y2))))
    color = (0, 255, 0)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3, cv2.LINE_AA)
    label = f"T ID {track.track_id}"
    label_y = max(18, y1 - 6)
    cv2.putText(frame, label, (x1, label_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)


def _clip_coordinate(value: float) -> int:
    return int(round(float(value)))


def _draw_detection(frame: np.ndarray, detection: DetectedPerson) -> None:
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = (_clip_coordinate(value) for value in detection.bbox_xyxy)
    x1, x2 = sorted((max(0, min(width - 1, x1)), max(0, min(width - 1, x2))))
    y1, y2 = sorted((max(0, min(height - 1, y1)), max(0, min(height - 1, y2))))
    color = (0, 255, 255)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1, cv2.LINE_AA)
    label = f"D {detection.confidence:.2f}"
    label_y = min(height - 4, y2 + 16)
    cv2.putText(frame, label, (x1, label_y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
