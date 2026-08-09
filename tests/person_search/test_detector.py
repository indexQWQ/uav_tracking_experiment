"""Tests for single-frame Phase 1A person detection."""

from __future__ import annotations

import unittest
from dataclasses import replace

import numpy as np

from uav_tracking.person_search.config import load_experiment_config
from uav_tracking.person_search.detector import PersonDetection, PersonDetector


class _FakeBoxes:
    def __init__(self, xyxy=(), confidence=(), class_ids=()) -> None:
        self.xyxy = np.asarray(xyxy, dtype=np.float32).reshape((-1, 4))
        self.conf = np.asarray(confidence, dtype=np.float32)
        self.cls = np.asarray(class_ids, dtype=np.float32)

    def __len__(self) -> int:
        return len(self.xyxy)


class _FakeResult:
    def __init__(self, boxes) -> None:
        self.boxes = boxes


class _FakeModel:
    def __init__(self, results=None) -> None:
        self.results = [] if results is None else results
        self.predict_calls: list[dict[str, object]] = []

    def predict(self, **kwargs):
        self.predict_calls.append(kwargs)
        return self.results


class PersonDetectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_experiment_config()

    def test_loads_model_once_and_reuses_it_for_frames(self) -> None:
        model = _FakeModel()
        model_paths = []

        def factory(path: str):
            model_paths.append(path)
            return model

        detector = PersonDetector(self.config, model_factory=factory)
        frame = self._frame()
        detector.detect(frame)
        detector.detect(frame)

        self.assertEqual([str(self.config.model)], model_paths)
        self.assertEqual(2, len(model.predict_calls))

    def test_returns_typed_person_detections_and_filters_other_classes(self) -> None:
        boxes = _FakeBoxes(
            xyxy=((1, 2, 30, 40), (10, 20, 50, 60)),
            confidence=(0.9, 0.8),
            class_ids=(0, 1),
        )
        model = _FakeModel([_FakeResult(boxes)])
        detector = PersonDetector(self.config, model_factory=lambda _: model)

        detections = detector.detect(self._frame())

        self.assertEqual(1, len(detections))
        self.assertIsInstance(detections[0], PersonDetection)
        self.assertEqual((1.0, 2.0, 30.0, 40.0), detections[0].bbox_xyxy)
        self.assertAlmostEqual(0.9, detections[0].confidence, places=6)
        self.assertTrue(all(detection.class_id == 0 for detection in detections))

    def test_returns_empty_list_when_no_people_are_detected(self) -> None:
        cases = ([], [_FakeResult(None)], [_FakeResult(_FakeBoxes())])
        for results in cases:
            with self.subTest(results=results):
                model = _FakeModel(results)
                detector = PersonDetector(self.config, model_factory=lambda _: model)
                self.assertEqual([], detector.detect(self._frame()))

    def test_passes_inference_settings_without_enabling_output(self) -> None:
        model = _FakeModel()
        detector = PersonDetector(self.config, model_factory=lambda _: model)
        frame = self._frame()

        detector.detect(frame)

        call = model.predict_calls[0]
        self.assertIs(frame, call["source"])
        self.assertEqual([0], call["classes"])
        self.assertEqual(self.config.inference.imgsz, call["imgsz"])
        self.assertEqual(self.config.inference.conf, call["conf"])
        self.assertEqual(self.config.inference.iou, call["iou"])
        self.assertEqual(self.config.inference.max_det, call["max_det"])
        self.assertEqual(self.config.inference.half, call["half"])
        self.assertFalse(call["save"])
        self.assertFalse(call["stream"])
        self.assertNotIn("device", call)

    def test_passes_an_explicit_device(self) -> None:
        inference = replace(self.config.inference, device="cpu")
        config = replace(self.config, inference=inference)
        model = _FakeModel()
        detector = PersonDetector(config, model_factory=lambda _: model)

        detector.detect(self._frame())

        self.assertEqual("cpu", model.predict_calls[0]["device"])

    def test_rejects_invalid_single_frames(self) -> None:
        model = _FakeModel()
        detector = PersonDetector(self.config, model_factory=lambda _: model)
        invalid_frames = (None, np.empty((0, 0, 3), dtype=np.uint8), np.zeros((8, 8), dtype=np.uint8))

        for frame in invalid_frames:
            with self.subTest(frame_type=type(frame).__name__):
                with self.assertRaises((TypeError, ValueError)):
                    detector.detect(frame)
        self.assertEqual([], model.predict_calls)

    @staticmethod
    def _frame() -> np.ndarray:
        return np.zeros((16, 24, 3), dtype=np.uint8)


if __name__ == "__main__":
    unittest.main()
