"""Tests for Phase 1A video and experiment-data writers."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from uav_tracking.person_search.result_writer import (
    ExperimentDataWriter,
    TrackedVideoWriter,
    experiment_output_directory,
)
from uav_tracking.person_search.detector import PersonDetection


@dataclass(frozen=True)
class _Track:
    bbox_xyxy: tuple[float, float, float, float]
    track_id: int
    confidence: float = 0.8
    class_id: int = 0


class TrackedVideoWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)

    def test_writes_only_tracked_mp4_with_source_metadata(self) -> None:
        output_directory = experiment_output_directory(self.root, "botsort_test")
        empty_frame = np.zeros((48, 64, 3), dtype=np.uint8)
        tracked_frame = empty_frame.copy()
        track = _Track((5, 6, 40, 42), 7)

        with TrackedVideoWriter(output_directory, fps=30.0, frame_size=(64, 48)) as writer:
            writer.write(empty_frame, [], [])
            writer.write(
                tracked_frame,
                [PersonDetection((5, 6, 40, 42), 0.9)],
                [track],
            )

        self.assertEqual(["tracked.mp4"], [path.name for path in output_directory.iterdir()])
        capture = cv2.VideoCapture(str(output_directory / "tracked.mp4"))
        self.assertTrue(capture.isOpened())
        self.assertAlmostEqual(30.0, capture.get(cv2.CAP_PROP_FPS), places=2)
        self.assertEqual(64, int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)))
        self.assertEqual(48, int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        self.assertEqual(2, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
        self.assertTrue(capture.read()[0])
        ok, annotated = capture.read()
        capture.release()
        self.assertTrue(ok)
        self.assertGreater(int(annotated.max()), 0)

    def test_refuses_to_overwrite_an_existing_experiment_directory(self) -> None:
        output_directory = experiment_output_directory(self.root, "existing")
        output_directory.mkdir(parents=True)

        with self.assertRaises(FileExistsError):
            TrackedVideoWriter(output_directory, fps=30.0, frame_size=(64, 48))

    def test_rejects_invalid_frame_metadata(self) -> None:
        output_directory = experiment_output_directory(self.root, "invalid_frame")
        writer = TrackedVideoWriter(output_directory, fps=30.0, frame_size=(64, 48))
        self.addCleanup(writer.close)

        with self.assertRaisesRegex(ValueError, "shape"):
            writer.write(np.zeros((32, 32, 3), dtype=np.uint8), [], [])

    def test_rejects_nested_or_empty_experiment_names(self) -> None:
        for name in ("", "../escape", "nested/name", ".", ".."):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    experiment_output_directory(self.root, name)


class ExperimentDataWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.output_directory = Path(self._temporary_directory.name) / "experiment"
        self.output_directory.mkdir()

    def test_writes_tracks_lifecycles_summary_and_log(self) -> None:
        metadata = {
            "experiment_name": "data_test",
            "source_video": "test.mp4",
            "model": "person.pt",
            "tracker_name": "botsort",
            "tracker_config": "botsort.yaml",
            "tracker_type": "botsort",
            "tracker_with_reid": False,
            "source_fps": 30.0,
            "output_fps": 30.0,
            "frame_width": 64,
            "frame_height": 48,
            "vid_stride": 1,
            "output_video": "tracked.mp4",
        }
        writer = ExperimentDataWriter(self.output_directory)
        writer.log_start(metadata)
        writer.record_frame(
            frame_index=0,
            source_frame_index=0,
            timestamp_seconds=0.0,
            detections=[
                PersonDetection((1, 2, 11, 22), 0.9),
                PersonDetection((3, 4, 13, 24), 0.8),
                PersonDetection((5, 6, 15, 26), 0.2),
            ],
            tracks=[_Track((1, 2, 11, 22), 1), _Track((3, 4, 13, 24), 2, 0.7)],
            untracked_detection_count=1,
            processing_time_ms=10.0,
        )
        writer.record_frame(
            frame_index=1,
            source_frame_index=1,
            timestamp_seconds=1 / 30,
            detections=[PersonDetection((2, 3, 12, 23), 0.75)],
            tracks=[_Track((2, 3, 12, 23), 1, 0.75)],
            untracked_detection_count=0,
            processing_time_ms=20.0,
        )
        writer.record_frame(
            frame_index=2,
            source_frame_index=2,
            timestamp_seconds=2 / 30,
            detections=[
                PersonDetection((4, 5, 14, 25), 0.4),
                PersonDetection((6, 7, 16, 27), 0.3),
            ],
            tracks=[],
            untracked_detection_count=2,
            processing_time_ms=30.0,
        )
        summary = writer.finalize(metadata, warmup_frames=1, output_fps=30.0)
        writer.close()

        expected = {
            "tracks.csv",
            "detections.csv",
            "frame_diagnostics.csv",
            "track_lifecycle.csv",
            "summary.json",
            "run.log",
        }
        self.assertEqual(expected, {path.name for path in self.output_directory.iterdir()})
        with (self.output_directory / "tracks.csv").open(encoding="utf-8", newline="") as stream:
            track_rows = list(csv.DictReader(stream))
        self.assertEqual(3, len(track_rows))
        self.assertEqual("0", track_rows[0]["frame_index"])
        self.assertEqual("2", track_rows[1]["track_id"])

        with (self.output_directory / "detections.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            detection_rows = list(csv.DictReader(stream))
        self.assertEqual(6, len(detection_rows))
        self.assertEqual("0", detection_rows[0]["class_id"])
        self.assertEqual("0.9", detection_rows[0]["confidence"])

        with (self.output_directory / "frame_diagnostics.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            diagnostic_rows = list(csv.DictReader(stream))
        self.assertEqual(3, len(diagnostic_rows))
        self.assertEqual("3", diagnostic_rows[0]["detection_count"])
        self.assertEqual("2", diagnostic_rows[0]["tracked_count"])
        self.assertEqual("1", diagnostic_rows[0]["untracked_detection_count"])

        with (self.output_directory / "track_lifecycle.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            lifecycle_rows = list(csv.DictReader(stream))
        self.assertEqual(2, len(lifecycle_rows))
        self.assertEqual("2", lifecycle_rows[0]["observed_frames"])
        self.assertEqual("2", lifecycle_rows[0]["lifespan_frames"])
        self.assertEqual("1", lifecycle_rows[1]["lifespan_frames"])

        loaded_summary = json.loads((self.output_directory / "summary.json").read_text("utf-8"))
        self.assertEqual(summary, loaded_summary)
        self.assertAlmostEqual(40.0, loaded_summary["fps"])
        self.assertEqual(2, loaded_summary["unique_track_ids"])
        self.assertEqual(2, loaded_summary["max_concurrent_tracks"])
        self.assertEqual([10.0, 20.0, 30.0], loaded_summary["frame_processing_time_ms"]["values"])
        self.assertEqual(1, loaded_summary["warmup_frames_excluded"])
        self.assertIn("[PERSON] experiment completed", (self.output_directory / "run.log").read_text("utf-8"))

        serialized_outputs = " ".join(
            path.read_text("utf-8").lower() for path in self.output_directory.iterdir()
        )
        for forbidden_metric in ("idsw", "idf1", "hota", "mota"):
            self.assertNotIn(forbidden_metric, serialized_outputs)

    def test_requires_existing_output_directory(self) -> None:
        with self.assertRaises(FileNotFoundError):
            ExperimentDataWriter(self.output_directory / "missing")


if __name__ == "__main__":
    unittest.main()
