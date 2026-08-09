"""Tests for Phase 1A experiment configuration loading and validation."""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import yaml

from uav_tracking.person_search.config import ConfigError, load_experiment_config


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASELINE_PATH = PROJECT_ROOT / "configs" / "experiments" / "baseline.yaml"
DETECTOR_SWEEP_PATHS = (
    PROJECT_ROOT / "configs" / "experiments" / "detector_conf025_iou070.yaml",
    PROJECT_ROOT / "configs" / "experiments" / "detector_conf025_iou050.yaml",
)
VISDRONE_SEQUENCE_MODELS = {
    PROJECT_ROOT
    / "configs"
    / "experiments"
    / "visdrone_uav0000249_00001.yaml": "models/visdrone_person_vehicle_finetune_960.pt",
    PROJECT_ROOT
    / "configs"
    / "experiments"
    / "visdrone_uav0000073_04464.yaml": "models/visdrone_person_vehicle_finetune_960.pt",
    PROJECT_ROOT
    / "configs"
    / "experiments"
    / "visdrone_uav0000073_04464_person.yaml": "models/visdrone_person.pt",
}


class ExperimentConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)
        self.config = self._build_project(self.root)

    def test_loads_repository_baseline(self) -> None:
        loaded = load_experiment_config()

        self.assertEqual((0,), loaded.inference.classes)
        self.assertEqual(960, loaded.inference.imgsz)
        self.assertIsNone(loaded.source_fps)
        self.assertEqual(7, len(loaded.trackers))
        self.assertEqual(BASELINE_PATH.resolve(), loaded.config_path)
        self.assertTrue(loaded.source.is_absolute())
        self.assertTrue(loaded.model.is_file())
        self.assertEqual(
            {
                "bytetrack": False,
                "botsort": False,
                "botsort_reid": True,
                "deepocsort": False,
                "deepocsort_reid": True,
                "tracktrack": False,
                "tracktrack_reid": True,
            },
            {tracker.name: tracker.with_reid for tracker in loaded.trackers},
        )
        botsort_reid = next(item for item in loaded.trackers if item.name == "botsort_reid")
        self.assertEqual(
            str((PROJECT_ROOT / "models" / "yolo26n-reid.onnx").resolve()),
            botsort_reid.parameters["model"],
        )
        deepocsort_reid = next(
            item for item in loaded.trackers if item.name == "deepocsort_reid"
        )
        self.assertEqual(
            str((PROJECT_ROOT / "models" / "yolo26n-reid.onnx").resolve()),
            deepocsort_reid.parameters["model"],
        )
        tracktrack_reid = next(
            item for item in loaded.trackers if item.name == "tracktrack_reid"
        )
        self.assertEqual(
            str((PROJECT_ROOT / "models" / "yolo26n-reid.onnx").resolve()),
            tracktrack_reid.parameters["model"],
        )

    def test_detector_sweep_changes_only_confidence_and_iou(self) -> None:
        baseline = yaml.safe_load(BASELINE_PATH.read_text(encoding="utf-8"))
        expected_values = ((0.25, 0.7), (0.25, 0.5))

        for path, (expected_conf, expected_iou) in zip(
            DETECTOR_SWEEP_PATHS, expected_values
        ):
            with self.subTest(config=path.name):
                candidate = yaml.safe_load(path.read_text(encoding="utf-8"))
                loaded = load_experiment_config(path, project_root=PROJECT_ROOT)
                candidate_inference = candidate["inference"].copy()
                baseline_inference = baseline["inference"].copy()
                candidate_inference.pop("conf")
                candidate_inference.pop("iou")
                baseline_inference.pop("conf")
                baseline_inference.pop("iou")

                self.assertEqual(baseline_inference, candidate_inference)
                self.assertEqual(baseline["source"], candidate["source"])
                self.assertEqual(baseline["model"], candidate["model"])
                self.assertEqual(baseline["runtime"], candidate["runtime"])
                self.assertEqual(baseline["trackers"], candidate["trackers"])
                self.assertEqual(expected_conf, loaded.inference.conf)
                self.assertEqual(expected_iou, loaded.inference.iou)

    def test_repository_visdrone_sequences_change_only_declared_inputs(self) -> None:
        baseline = yaml.safe_load(BASELINE_PATH.read_text(encoding="utf-8"))
        comparable_baseline = baseline.copy()
        comparable_baseline.pop("source")
        comparable_baseline.pop("model")

        for path, expected_model in VISDRONE_SEQUENCE_MODELS.items():
            with self.subTest(config=path.name):
                candidate = yaml.safe_load(path.read_text(encoding="utf-8"))
                loaded = load_experiment_config(path, project_root=PROJECT_ROOT)
                comparable_candidate = candidate.copy()
                comparable_candidate.pop("source")
                comparable_candidate.pop("source_fps")
                comparable_candidate.pop("model")

                self.assertEqual(comparable_baseline, comparable_candidate)
                self.assertTrue(loaded.source.is_dir())
                self.assertEqual(30.0, loaded.source_fps)
                self.assertEqual((PROJECT_ROOT / expected_model).resolve(), loaded.model)

    def test_resolves_relative_paths_from_project_root(self) -> None:
        loaded = self._load()

        self.assertEqual((self.root / "data" / "input.mp4").resolve(), loaded.source)
        self.assertEqual((self.root / "models" / "model.pt").resolve(), loaded.model)
        self.assertTrue(all(tracker.path.is_absolute() for tracker in loaded.trackers))

    def test_rejects_missing_video(self) -> None:
        self.config["source"] = "data/missing.mp4"

        with self.assertRaisesRegex(ConfigError, "Input source does not exist"):
            self._load()

    def test_loads_image_sequence_with_explicit_configured_fps(self) -> None:
        sequence = self.root / "data" / "sequence"
        sequence.mkdir()
        cv_frame = b"frame content is validated when the sequence is opened"
        (sequence / "0000001.jpg").write_bytes(cv_frame)
        self.config["source"] = "data/sequence"
        self.config["source_fps"] = 25.0

        loaded = self._load()

        self.assertEqual(sequence.resolve(), loaded.source)
        self.assertEqual(25.0, loaded.source_fps)

    def test_requires_sequence_fps_and_rejects_it_for_video_sources(self) -> None:
        sequence = self.root / "data" / "sequence"
        sequence.mkdir()
        self.config["source"] = "data/sequence"
        with self.assertRaisesRegex(ConfigError, "requires source_fps"):
            self._load()

        self.config["source"] = "data/input.mp4"
        self.config["source_fps"] = 25.0
        with self.assertRaisesRegex(ConfigError, "only allowed"):
            self._load()

    def test_rejects_missing_model(self) -> None:
        self.config["model"] = "models/missing.pt"

        with self.assertRaisesRegex(ConfigError, "Model does not exist"):
            self._load()

    def test_rejects_missing_tracker_yaml(self) -> None:
        self.config["trackers"][3] = "trackers/missing.yaml"

        with self.assertRaisesRegex(ConfigError, "Tracker config does not exist"):
            self._load()

    def test_rejects_duplicate_tracker_paths(self) -> None:
        self.config["trackers"][6] = self.config["trackers"][0]

        with self.assertRaisesRegex(ConfigError, "unique config paths"):
            self._load()

    def test_rejects_non_person_classes(self) -> None:
        for classes in ([0, 1], [False]):
            with self.subTest(classes=classes):
                config = copy.deepcopy(self.config)
                config["inference"]["classes"] = classes
                with self.assertRaisesRegex(ConfigError, r"must be exactly \[0\]"):
                    self._load(config)

    def test_rejects_missing_required_fields(self) -> None:
        cases = (("top-level", ("runtime",)), ("nested", ("inference", "imgsz")))
        for label, path in cases:
            with self.subTest(label=label):
                config = copy.deepcopy(self.config)
                if len(path) == 1:
                    del config[path[0]]
                else:
                    del config[path[0]][path[1]]
                with self.assertRaisesRegex(ConfigError, "missing required field"):
                    self._load(config)

    def test_rejects_invalid_inference_parameters(self) -> None:
        invalid_values = {
            "imgsz": 0,
            "conf": 1.1,
            "iou": -0.1,
            "max_det": True,
            "device": "",
            "half": "yes",
            "vid_stride": 0,
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                config = copy.deepcopy(self.config)
                config["inference"][field] = value
                with self.assertRaisesRegex(ConfigError, field):
                    self._load(config)

    def test_rejects_invalid_runtime_parameters(self) -> None:
        invalid_values = {
            "warmup_frames": -1,
            "trajectory_length": 0,
            "save_video": 1,
            "save_csv": "yes",
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                config = copy.deepcopy(self.config)
                config["runtime"][field] = value
                with self.assertRaisesRegex(ConfigError, field):
                    self._load(config)

    def test_rejects_wrong_tracker_count(self) -> None:
        self.config["trackers"].pop()

        with self.assertRaisesRegex(ConfigError, "exactly 7"):
            self._load()

    def test_identifies_plain_and_reid_tracker_configs(self) -> None:
        loaded = self._load()
        reid_by_name = {tracker.name: tracker.with_reid for tracker in loaded.trackers}

        self.assertFalse(reid_by_name["tracker_0"])
        self.assertTrue(reid_by_name["tracker_1"])

    def test_resolves_explicit_reid_model_and_rejects_a_missing_one(self) -> None:
        reid_model = self.root / "models" / "reid.onnx"
        reid_model.write_bytes(b"reid")
        tracker_path = self.root / self.config["trackers"][1]
        tracker = yaml.safe_load(tracker_path.read_text(encoding="utf-8"))
        tracker["model"] = "models/reid.onnx"
        tracker_path.write_text(yaml.safe_dump(tracker), encoding="utf-8")

        loaded = self._load()
        loaded_tracker = next(item for item in loaded.trackers if item.name == "tracker_1")
        self.assertEqual(str(reid_model.resolve()), loaded_tracker.parameters["model"])

        tracker["model"] = "models/missing.onnx"
        tracker_path.write_text(yaml.safe_dump(tracker), encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "Tracker ReID model does not exist"):
            self._load()

    def test_rejects_invalid_tracker_yaml(self) -> None:
        tracker_path = self.root / self.config["trackers"][0]
        tracker = yaml.safe_load(tracker_path.read_text(encoding="utf-8"))
        del tracker["match_thresh"]
        tracker_path.write_text(yaml.safe_dump(tracker), encoding="utf-8")

        with self.assertRaisesRegex(ConfigError, "missing required field.*match_thresh"):
            self._load()

    def test_rejects_non_boolean_with_reid(self) -> None:
        tracker_path = self.root / self.config["trackers"][1]
        tracker = yaml.safe_load(tracker_path.read_text(encoding="utf-8"))
        tracker["with_reid"] = "true"
        tracker_path.write_text(yaml.safe_dump(tracker), encoding="utf-8")

        with self.assertRaisesRegex(ConfigError, "with_reid.*boolean"):
            self._load()

    def _load(self, config: dict[str, object] | None = None):
        config_path = self.root / "baseline.yaml"
        contents = self.config if config is None else config
        config_path.write_text(yaml.safe_dump(contents, sort_keys=False), encoding="utf-8")
        return load_experiment_config("baseline.yaml", project_root=self.root)

    @staticmethod
    def _build_project(root: Path) -> dict[str, object]:
        (root / "data").mkdir()
        (root / "models").mkdir()
        (root / "trackers").mkdir()
        (root / "data" / "input.mp4").write_bytes(b"video")
        (root / "models" / "model.pt").write_bytes(b"model")

        tracker_paths = []
        for index in range(7):
            relative_path = f"trackers/tracker_{index}.yaml"
            tracker = {
                "tracker_type": "test_tracker",
                "track_high_thresh": 0.5,
                "track_low_thresh": 0.1,
                "new_track_thresh": 0.5,
                "track_buffer": 30,
                "match_thresh": 0.8,
                "with_reid": index % 2 == 1,
                "model": "auto",
            }
            (root / relative_path).write_text(yaml.safe_dump(tracker), encoding="utf-8")
            tracker_paths.append(relative_path)

        return {
            "source": "data/input.mp4",
            "model": "models/model.pt",
            "inference": {
                "classes": [0],
                "imgsz": 960,
                "conf": 0.1,
                "iou": 0.7,
                "max_det": 1000,
                "device": "auto",
                "half": True,
                "vid_stride": 1,
            },
            "runtime": {
                "warmup_frames": 10,
                "trajectory_length": 30,
                "save_video": True,
                "save_csv": True,
            },
            "trackers": tracker_paths,
        }


if __name__ == "__main__":
    unittest.main()
