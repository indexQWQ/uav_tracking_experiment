"""Single-frame person detection for the Phase 1A benchmark."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
from ultralytics import YOLO

from uav_tracking.person_search.config import ExperimentConfig


PERSON_CLASS_ID = 0


@dataclass(frozen=True)
class PersonDetection:
    """One detected person represented by an ``xyxy`` bounding box."""

    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    class_id: int = PERSON_CLASS_ID

    def __post_init__(self) -> None:
        x1, y1, x2, y2 = self.bbox_xyxy
        if x2 < x1 or y2 < y1:
            raise ValueError("PersonDetection bbox_xyxy must satisfy x2 >= x1 and y2 >= y1")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("PersonDetection confidence must be between 0 and 1")
        if self.class_id != PERSON_CLASS_ID:
            raise ValueError("PersonDetection class_id must be 0")


class _PredictionModel(Protocol):
    def predict(self, source: np.ndarray, **kwargs: object) -> Sequence[object]:
        """Run prediction for one image."""


ModelFactory = Callable[[str], _PredictionModel]


class PersonDetector:
    """Load one YOLO model and apply it repeatedly to individual frames."""

    def __init__(
        self,
        config: ExperimentConfig,
        *,
        model_factory: ModelFactory | None = None,
    ) -> None:
        self._config = config
        factory = YOLO if model_factory is None else model_factory
        self._model = factory(str(config.model))

    def detect(self, frame: np.ndarray) -> list[PersonDetection]:
        """Detect people in one BGR image without tracking or writing output."""

        _validate_frame(frame)
        results = self._model.predict(source=frame, **self._prediction_arguments())
        if not results:
            return []
        return _person_detections_from_result(results[0])

    def _prediction_arguments(self) -> dict[str, object]:
        inference = self._config.inference
        arguments: dict[str, object] = {
            "classes": [PERSON_CLASS_ID],
            "imgsz": inference.imgsz,
            "conf": inference.conf,
            "iou": inference.iou,
            "max_det": inference.max_det,
            "half": inference.half,
            "save": False,
            "stream": False,
            "verbose": False,
        }
        if inference.device.casefold() != "auto":
            arguments["device"] = inference.device
        return arguments


def _validate_frame(frame: np.ndarray) -> None:
    if not isinstance(frame, np.ndarray):
        raise TypeError("frame must be a numpy.ndarray")
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0:
        raise ValueError("frame must be a non-empty HxWx3 image")


def _person_detections_from_result(result: object) -> list[PersonDetection]:
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []

    coordinates = _to_list(getattr(boxes, "xyxy", None), "boxes.xyxy")
    confidences = _to_list(getattr(boxes, "conf", None), "boxes.conf")
    class_ids = _to_list(getattr(boxes, "cls", None), "boxes.cls")
    if not (len(coordinates) == len(confidences) == len(class_ids)):
        raise ValueError("YOLO result contains inconsistent box, confidence, and class lengths")

    detections = []
    for bbox, confidence, class_id in zip(coordinates, confidences, class_ids):
        if int(class_id) != PERSON_CLASS_ID:
            continue
        if not isinstance(bbox, Sequence) or len(bbox) != 4:
            raise ValueError("YOLO result bbox must contain four xyxy coordinates")
        detections.append(
            PersonDetection(
                bbox_xyxy=tuple(float(value) for value in bbox),
                confidence=float(confidence),
            )
        )
    return detections


def _to_list(value: object, field: str) -> list[Any]:
    if value is None:
        raise ValueError(f"YOLO result is missing {field}")
    if hasattr(value, "cpu"):
        value = value.cpu()
    if not hasattr(value, "tolist"):
        raise TypeError(f"YOLO result {field} must support tolist()")
    converted = value.tolist()
    if not isinstance(converted, list):
        raise TypeError(f"YOLO result {field} must convert to a list")
    return converted
