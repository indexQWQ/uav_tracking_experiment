"""Tests for sequential YAML-selected person tracker experiment control."""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from uav_tracking.person_search import experiment as experiment_module
from uav_tracking.person_search.config import load_experiment_config
from uav_tracking.person_search.detector import PersonDetection
from uav_tracking.person_search.experiment import (
    PersonTrack,
    PersonTrackingExperiment,
    select_tracker_config,
)


class _FakeCapture:
    def __init__(self, frames: list[np.ndarray], fps: float = 30.0) -> None:
        self.frames = frames
        self.fps = fps
        self.index = 0
        self.released = False

    def isOpened(self) -> bool:
        return True

    def read(self):
        if self.index >= len(self.frames):
            return False, None
        frame = self.frames[self.index]
        self.index += 1
        return True, frame

    def get(self, property_id: int) -> float:
        values = {
            cv2.CAP_PROP_FPS: self.fps,
            cv2.CAP_PROP_FRAME_WIDTH: self.frames[0].shape[1],
            cv2.CAP_PROP_FRAME_HEIGHT: self.frames[0].shape[0],
        }
        return float(values[property_id])

    def release(self) -> None:
        self.released = True


class _FakeDetector:
    def __init__(self) -> None:
        self.frames: list[np.ndarray] = []

    def detect(self, frame: np.ndarray) -> list[PersonDetection]:
        self.frames.append(frame)
        return [PersonDetection((1, 2, 10, 12), 0.9)]


class _EmptyDetector:
    def detect(self, frame: np.ndarray) -> list[PersonDetection]:
        return []


class _FakeTracker:
    def __init__(self) -> None:
        self.batch_sizes = []
        self.frames = []

    def update(self, results, img=None, **kwargs):
        self.batch_sizes.append(len(results))
        self.frames.append(img)
        track_id = len(self.frames)
        return np.asarray([[1, 2, 10, 12, track_id, 0.9, 0, 0]], dtype=np.float32)


class _FakeWriter:
    def __init__(self, output_directory: Path, fps: float, frame_size: tuple[int, int]) -> None:
        self.path = output_directory / "tracked.mp4"
        self.fps = fps
        self.frame_size = frame_size
        self.writes: list[tuple[np.ndarray, list[PersonDetection], list[PersonTrack]]] = []
        self.closed = False

    def write(
        self,
        frame: np.ndarray,
        detections: list[PersonDetection],
        tracks: list[PersonTrack],
    ) -> None:
        self.writes.append((frame, detections, tracks))

    def close(self) -> None:
        self.closed = True


class _FakeDataWriter:
    def __init__(self) -> None:
        self.started_metadata = None
        self.records = []
        self.finalized = None
        self.tracker_runtime = None
        self.failure_logged = False
        self.closed = False

    def log_start(self, metadata):
        self.started_metadata = metadata

    def record_frame(self, **record):
        self.records.append(record)

    def log_tracker_runtime(self, runtime):
        self.tracker_runtime = runtime

    def finalize(self, metadata, *, warmup_frames, output_fps):
        self.finalized = (metadata, warmup_frames, output_fps)
        return {}

    def log_failure(self):
        self.failure_logged = True

    def close(self):
        self.closed = True


class PersonTrackingExperimentTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)
        source = self.root / "input.mp4"
        source.write_bytes(b"test")
        self.config = replace(load_experiment_config(), project_root=self.root, source=source)
        self.botsort = next(item for item in self.config.trackers if item.name == "botsort")
        self.botsort_reid = next(item for item in self.config.trackers if item.name == "botsort_reid")
        self.bytetrack = next(item for item in self.config.trackers if item.name == "bytetrack")
        self.deepocsort = next(item for item in self.config.trackers if item.name == "deepocsort")
        self.deepocsort_reid = next(
            item for item in self.config.trackers if item.name == "deepocsort_reid"
        )
        self.tracktrack = next(item for item in self.config.trackers if item.name == "tracktrack")
        self.tracktrack_reid = next(
            item for item in self.config.trackers if item.name == "tracktrack_reid"
        )

    def test_processes_frames_and_initializes_detector_and_tracker_once(self) -> None:
        frames = [np.zeros((24, 32, 3), dtype=np.uint8) for _ in range(3)]
        capture = _FakeCapture(frames)
        detector = _FakeDetector()
        tracker = _FakeTracker()
        data_writer = _FakeDataWriter()
        writers = []
        detector_configs = []
        tracker_configs = []

        def detector_factory(config):
            detector_configs.append(config)
            return detector

        def tracker_factory(config):
            tracker_configs.append(config)
            return tracker

        def writer_factory(path, fps, size):
            writer = _FakeWriter(path, fps, size)
            writers.append(writer)
            return writer

        result = PersonTrackingExperiment(
            self.config,
            "unit_test",
            self.botsort,
            detector_factory=detector_factory,
            tracker_factory=tracker_factory,
            writer_factory=writer_factory,
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertEqual(1, len(detector_configs))
        self.assertEqual(1, len(tracker_configs))
        self.assertEqual("botsort", tracker_configs[0].tracker_type)
        self.assertFalse(tracker_configs[0].with_reid)
        self.assertEqual(3, len(detector.frames))
        self.assertEqual([1, 1, 1], tracker.batch_sizes)
        self.assertEqual(3, len(writers[0].writes))
        self.assertEqual([1, 2, 3], [item[2][0].track_id for item in writers[0].writes])
        self.assertTrue(all(len(item[1]) == 1 for item in writers[0].writes))
        self.assertEqual([0, 1, 2], [item["frame_index"] for item in data_writer.records])
        self.assertEqual([0, 1, 2], [item["source_frame_index"] for item in data_writer.records])
        self.assertTrue(all(item["processing_time_ms"] >= 0 for item in data_writer.records))
        self.assertTrue(all(len(item["detections"]) == 1 for item in data_writer.records))
        self.assertTrue(all(item["untracked_detection_count"] == 0 for item in data_writer.records))
        self.assertEqual("unit_test", data_writer.started_metadata["experiment_name"])
        self.assertEqual("botsort", data_writer.started_metadata["tracker_name"])
        self.assertEqual({"reid_enabled": False}, data_writer.tracker_runtime)
        self.assertIsNotNone(data_writer.finalized)
        self.assertTrue(data_writer.closed)
        self.assertTrue(writers[0].closed)
        self.assertTrue(capture.released)
        self.assertEqual(3, result.frames_written)
        self.assertEqual(30.0, result.fps)
        self.assertEqual((32, 24), result.frame_size)

    def test_preserves_detection_index_for_exact_untracked_count(self) -> None:
        tracker_output = np.asarray(
            [[1, 2, 10, 12, 7, 0.9, 0, 1]], dtype=np.float32
        )

        tracks = experiment_module._person_tracks(tracker_output)

        self.assertEqual(1, tracks[0].detection_index)
        self.assertEqual(2, experiment_module._untracked_detection_count(3, tracks))

    def test_applies_video_stride_and_adjusts_output_fps(self) -> None:
        frames = [np.zeros((24, 32, 3), dtype=np.uint8) for _ in range(5)]
        capture = _FakeCapture(frames, fps=30.0)
        detector = _FakeDetector()
        tracker = _FakeTracker()
        data_writer = _FakeDataWriter()
        writer = _FakeWriter(self.root / "unused", 0, (0, 0))
        inference = replace(self.config.inference, vid_stride=2)
        config = replace(self.config, inference=inference)

        result = PersonTrackingExperiment(
            config,
            "stride_test",
            self.botsort,
            detector_factory=lambda _: detector,
            tracker_factory=lambda _: tracker,
            writer_factory=lambda path, fps, size: _capture_writer_metadata(writer, path, fps, size),
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertEqual(3, result.frames_written)
        self.assertEqual(15.0, result.fps)
        self.assertEqual(3, len(writer.writes))
        self.assertEqual([0, 2, 4], [item["source_frame_index"] for item in data_writer.records])
        self.assertEqual([0.0, 2 / 30, 4 / 30], [item["timestamp_seconds"] for item in data_writer.records])
        self.assertEqual(15.0, data_writer.finalized[2])

    def test_disables_video_output_when_configured(self) -> None:
        frames = [np.zeros((24, 32, 3), dtype=np.uint8)]
        capture = _FakeCapture(frames)
        data_writer = _FakeDataWriter()
        runtime = replace(self.config.runtime, save_video=False)
        config = replace(self.config, runtime=runtime)

        result = PersonTrackingExperiment(
            config,
            "metrics_only",
            self.botsort,
            detector_factory=lambda _: _FakeDetector(),
            tracker_factory=lambda _: _FakeTracker(),
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertIsNone(result.output_path)
        self.assertIsNone(data_writer.started_metadata["output_video"])
        self.assertFalse(data_writer.started_metadata["save_video"])
        self.assertFalse((self.root / "outputs" / "person" / "metrics_only" / "tracked.mp4").exists())

    def test_reads_image_sequence_and_records_numeric_source_frame_indices(self) -> None:
        sequence = self.root / "sequence"
        sequence.mkdir()
        for number in range(1, 4):
            frame = np.full((24, 32, 3), number, dtype=np.uint8)
            self.assertTrue(cv2.imwrite(str(sequence / f"{number:07d}.jpg"), frame))
        config = replace(self.config, source=sequence, source_fps=25.0)
        data_writer = _FakeDataWriter()
        writer = _FakeWriter(self.root / "unused", 0, (0, 0))

        result = PersonTrackingExperiment(
            config,
            "sequence_test",
            self.botsort,
            detector_factory=lambda _: _FakeDetector(),
            tracker_factory=lambda _: _FakeTracker(),
            writer_factory=lambda path, fps, size: _capture_writer_metadata(
                writer, path, fps, size
            ),
            data_writer_factory=lambda _: data_writer,
        ).run()

        self.assertEqual(3, result.frames_written)
        self.assertEqual(25.0, result.fps)
        self.assertEqual([1, 2, 3], [item["source_frame_index"] for item in data_writer.records])
        self.assertEqual([0.0, 1 / 25, 2 / 25], [item["timestamp_seconds"] for item in data_writer.records])
        self.assertEqual("image_sequence", data_writer.started_metadata["source_kind"])
        self.assertEqual("configured", data_writer.started_metadata["source_fps_origin"])

    def test_refuses_existing_output_before_initializing_components(self) -> None:
        output_directory = self.root / "outputs" / "person" / "existing"
        output_directory.mkdir(parents=True)
        factory_calls = []

        with self.assertRaises(FileExistsError):
            PersonTrackingExperiment(
                self.config,
                "existing",
                self.botsort,
                detector_factory=lambda _: factory_calls.append("detector"),
                tracker_factory=lambda _: factory_calls.append("tracker"),
            ).run()
        self.assertEqual([], factory_calls)

    def test_real_supported_trackers_handle_a_frame_without_detections(self) -> None:
        for tracker_config in (self.botsort, self.bytetrack, self.deepocsort, self.tracktrack):
            with self.subTest(tracker=tracker_config.name):
                frame = np.zeros((24, 32, 3), dtype=np.uint8)
                capture = _FakeCapture([frame])
                writer = _FakeWriter(self.root / "unused", 0, (0, 0))
                data_writer = _FakeDataWriter()
                result = PersonTrackingExperiment(
                    self.config,
                    f"empty_{tracker_config.name}",
                    tracker_config,
                    detector_factory=lambda _: _EmptyDetector(),
                    writer_factory=lambda path, fps, size: _capture_writer_metadata(
                        writer, path, fps, size
                    ),
                    data_writer_factory=lambda _: data_writer,
                    capture_factory=lambda _: capture,
                ).run()

                self.assertEqual(1, result.frames_written)
                self.assertEqual(1, len(writer.writes))
                self.assertEqual([], writer.writes[0][1])
                self.assertEqual([], writer.writes[0][2])

    def test_real_botsort_reid_embeds_a_detection_and_initializes_once(self) -> None:
        frame = np.zeros((24, 32, 3), dtype=np.uint8)
        capture = _FakeCapture([frame])
        writer = _FakeWriter(self.root / "unused", 0, (0, 0))
        data_writer = _FakeDataWriter()
        tracker_configs = []

        def tracker_factory(config):
            tracker_configs.append(config)
            return experiment_module._create_tracker(config)

        result = PersonTrackingExperiment(
            self.config,
            "botsort_reid_detection",
            self.botsort_reid,
            detector_factory=lambda _: _FakeDetector(),
            tracker_factory=tracker_factory,
            writer_factory=lambda path, fps, size: _capture_writer_metadata(
                writer, path, fps, size
            ),
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertEqual(1, result.frames_written)
        self.assertEqual(1, len(tracker_configs))
        self.assertTrue(tracker_configs[0].with_reid)
        self.assertEqual(1, len(writer.writes[0][2]))
        self.assertEqual("cuda:0", data_writer.tracker_runtime["reid_device"])
        self.assertIn("CUDAExecutionProvider", data_writer.tracker_runtime["execution_providers"])

    def test_real_deepocsort_reid_embeds_a_detection_and_initializes_once(self) -> None:
        frame = np.zeros((24, 32, 3), dtype=np.uint8)
        capture = _FakeCapture([frame])
        writer = _FakeWriter(self.root / "unused", 0, (0, 0))
        data_writer = _FakeDataWriter()
        tracker_configs = []

        def tracker_factory(config):
            tracker_configs.append(config)
            return experiment_module._create_tracker(config)

        result = PersonTrackingExperiment(
            self.config,
            "deepocsort_reid_detection",
            self.deepocsort_reid,
            detector_factory=lambda _: _FakeDetector(),
            tracker_factory=tracker_factory,
            writer_factory=lambda path, fps, size: _capture_writer_metadata(
                writer, path, fps, size
            ),
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertEqual(1, result.frames_written)
        self.assertEqual(1, len(tracker_configs))
        self.assertTrue(tracker_configs[0].with_reid)
        self.assertEqual(1, len(writer.writes[0][1]))
        self.assertEqual("cuda:0", data_writer.tracker_runtime["reid_device"])
        self.assertIn("CUDAExecutionProvider", data_writer.tracker_runtime["execution_providers"])

    def test_real_tracktrack_reid_embeds_a_detection_and_initializes_once(self) -> None:
        frame = np.zeros((24, 32, 3), dtype=np.uint8)
        capture = _FakeCapture([frame])
        writer = _FakeWriter(self.root / "unused", 0, (0, 0))
        data_writer = _FakeDataWriter()
        tracker_configs = []

        def tracker_factory(config):
            tracker_configs.append(config)
            return experiment_module._create_tracker(config)

        result = PersonTrackingExperiment(
            self.config,
            "tracktrack_reid_detection",
            self.tracktrack_reid,
            detector_factory=lambda _: _FakeDetector(),
            tracker_factory=tracker_factory,
            writer_factory=lambda path, fps, size: _capture_writer_metadata(
                writer, path, fps, size
            ),
            data_writer_factory=lambda _: data_writer,
            capture_factory=lambda _: capture,
        ).run()

        self.assertEqual(1, result.frames_written)
        self.assertEqual(1, len(tracker_configs))
        self.assertTrue(tracker_configs[0].with_reid)
        self.assertEqual(1, len(writer.writes))
        self.assertEqual("cuda:0", data_writer.tracker_runtime["reid_device"])
        self.assertIn("CUDAExecutionProvider", data_writer.tracker_runtime["execution_providers"])

    def test_selects_only_tracker_yaml_listed_by_the_experiment(self) -> None:
        selected = select_tracker_config(self.config, self.bytetrack.path)
        self.assertEqual("bytetrack", selected.tracker_type)
        self.assertFalse(selected.with_reid)

        with self.assertRaisesRegex(ValueError, "not listed"):
            select_tracker_config(self.config, "configs/trackers/not-present.yaml")

def _capture_writer_metadata(writer: _FakeWriter, path: Path, fps: float, size: tuple[int, int]) -> _FakeWriter:
    writer.path = path / "tracked.mp4"
    writer.fps = fps
    writer.frame_size = size
    return writer


if __name__ == "__main__":
    unittest.main()
