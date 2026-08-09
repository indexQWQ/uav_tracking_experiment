"""Evaluate recorded Phase 1A person detections against VisDrone Ground Truth."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from uav_tracking.person_search.ground_truth import (
    PERSON_CATEGORY_IDS,
    IgnoredRegion,
    PersonGroundTruth,
    VisDroneSequenceGroundTruth,
)


@dataclass(frozen=True)
class RecordedDetection:
    frame_index: int
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class RecallBreakdown:
    group: str
    ground_truth_boxes: int
    true_positives: int
    false_negatives: int
    recall: float


@dataclass(frozen=True)
class DetectionEvaluation:
    protocol: str
    person_category_ids: tuple[int, ...]
    iou_threshold: float
    ignore_overlap_threshold: float
    minimum_confidence: float
    frames_evaluated: int
    ground_truth_boxes: int
    recorded_prediction_boxes: int
    confidence_filtered_predictions: int
    prediction_boxes: int
    ignored_predictions: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1: float
    bbox_height_breakdown_definition: str
    recall_by_bbox_height: tuple[RecallBreakdown, ...]
    recall_by_occlusion: tuple[RecallBreakdown, ...]
    recall_by_truncation: tuple[RecallBreakdown, ...]

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def evaluate_recorded_detections(
    detections_path: str | Path,
    ground_truth: VisDroneSequenceGroundTruth,
    *,
    iou_threshold: float = 0.5,
    ignore_overlap_threshold: float = 0.5,
    minimum_confidence: float = 0.0,
    person_category_ids: frozenset[int] = PERSON_CATEGORY_IDS,
) -> DetectionEvaluation:
    """Calculate one operating point using exact one-to-one frame matching."""
    _validate_threshold(iou_threshold, "iou_threshold")
    _validate_threshold(ignore_overlap_threshold, "ignore_overlap_threshold")
    _validate_confidence(minimum_confidence)
    if not person_category_ids:
        raise ValueError("person_category_ids cannot be empty")
    recorded_prediction_count, predictions, prediction_count = _load_filtered_predictions(
        detections_path, ground_truth.frame_count, minimum_confidence
    )
    gt_count, tp, ignored_count, outcomes = _match_all_frames(
        predictions,
        ground_truth,
        person_category_ids,
        iou_threshold,
        ignore_overlap_threshold,
    )
    evaluated_predictions = prediction_count - ignored_count
    fp, fn, precision, recall, f1 = _detection_metrics(
        tp, gt_count, evaluated_predictions
    )
    return DetectionEvaluation(
        protocol="project_person_categories_1_2",
        person_category_ids=tuple(sorted(person_category_ids)),
        iou_threshold=iou_threshold,
        ignore_overlap_threshold=ignore_overlap_threshold,
        minimum_confidence=minimum_confidence,
        frames_evaluated=ground_truth.frame_count,
        ground_truth_boxes=gt_count,
        recorded_prediction_boxes=recorded_prediction_count,
        confidence_filtered_predictions=recorded_prediction_count - prediction_count,
        prediction_boxes=prediction_count,
        ignored_predictions=ignored_count,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        bbox_height_breakdown_definition="project_defined_height_px: <=30, >30_to_60, >60",
        recall_by_bbox_height=_recall_breakdown(
            outcomes,
            _bbox_height_group,
            ("height_le_30_px", "height_gt_30_le_60_px", "height_gt_60_px"),
        ),
        recall_by_occlusion=_recall_breakdown(
            outcomes, lambda target: f"occlusion_{target.occlusion}", _visibility_groups("occlusion")
        ),
        recall_by_truncation=_recall_breakdown(
            outcomes, lambda target: f"truncation_{target.truncation}", _visibility_groups("truncation")
        ),
    )


def _detection_metrics(
    true_positives: int, ground_truth_count: int, evaluated_predictions: int
) -> tuple[int, int, float, float, float]:
    false_positives = evaluated_predictions - true_positives
    false_negatives = ground_truth_count - true_positives
    precision = true_positives / evaluated_predictions if evaluated_predictions else 0.0
    recall = true_positives / ground_truth_count if ground_truth_count else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return false_positives, false_negatives, precision, recall, f1


def _load_filtered_predictions(
    path: str | Path, frame_count: int, minimum_confidence: float
) -> tuple[int, dict[int, tuple[RecordedDetection, ...]], int]:
    recorded = _load_recorded_detections(path, frame_count)
    filtered = _filter_predictions(recorded, minimum_confidence)
    recorded_count = sum(len(items) for items in recorded.values())
    filtered_count = sum(len(items) for items in filtered.values())
    return recorded_count, filtered, filtered_count


def _filter_predictions(
    predictions: dict[int, tuple[RecordedDetection, ...]], minimum_confidence: float
) -> dict[int, tuple[RecordedDetection, ...]]:
    return {
        frame: tuple(
            detection
            for detection in items
            if detection.confidence >= minimum_confidence
        )
        for frame, items in predictions.items()
    }


def _match_all_frames(
    predictions: dict[int, tuple[RecordedDetection, ...]],
    ground_truth: VisDroneSequenceGroundTruth,
    person_category_ids: frozenset[int],
    iou_threshold: float,
    ignore_overlap_threshold: float,
) -> tuple[int, int, int, list[tuple[PersonGroundTruth, bool]]]:
    gt_count = tp = ignored_count = 0
    outcomes: list[tuple[PersonGroundTruth, bool]] = []
    for frame_index in range(1, ground_truth.frame_count + 1):
        frame_gt = tuple(
            item
            for item in ground_truth.persons_by_frame.get(frame_index, ())
            if item.category_id in person_category_ids
        )
        kept, ignored = _drop_ignored_predictions(
            predictions.get(frame_index, ()),
            ground_truth.ignored_regions_by_frame.get(frame_index, ()),
            ignore_overlap_threshold,
        )
        matched_indices = _matched_ground_truth_indices(kept, frame_gt, iou_threshold)
        gt_count += len(frame_gt)
        tp += len(matched_indices)
        ignored_count += ignored
        outcomes.extend(
            (target, index in matched_indices) for index, target in enumerate(frame_gt)
        )
    return gt_count, tp, ignored_count, outcomes


def _recall_breakdown(
    outcomes: list[tuple[PersonGroundTruth, bool]],
    group_for: Callable[[PersonGroundTruth], str],
    groups: tuple[str, ...],
) -> tuple[RecallBreakdown, ...]:
    counts = {group: [0, 0] for group in groups}
    for target, matched in outcomes:
        group_counts = counts[group_for(target)]
        group_counts[0] += 1
        group_counts[1] += int(matched)
    return tuple(
        RecallBreakdown(
            group=group,
            ground_truth_boxes=ground_truth_count,
            true_positives=true_positives,
            false_negatives=ground_truth_count - true_positives,
            recall=true_positives / ground_truth_count if ground_truth_count else 0.0,
        )
        for group, (ground_truth_count, true_positives) in counts.items()
    )


def _bbox_height_group(target: PersonGroundTruth) -> str:
    height = target.bbox_xyxy[3] - target.bbox_xyxy[1]
    if height <= 30.0:
        return "height_le_30_px"
    if height <= 60.0:
        return "height_gt_30_le_60_px"
    return "height_gt_60_px"


def _visibility_groups(attribute: str) -> tuple[str, ...]:
    return tuple(f"{attribute}_{value}" for value in range(3))


def _load_recorded_detections(
    path: str | Path, frame_count: int
) -> dict[int, tuple[RecordedDetection, ...]]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Recorded detections do not exist: {source}")
    groups: defaultdict[int, list[RecordedDetection]] = defaultdict(list)
    with source.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"source_frame_index", "class_id", "confidence", "x1", "y1", "x2", "y2"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("detections.csv is missing required columns")
        for line_number, row in enumerate(reader, 2):
            detection = _parse_detection_row(row, line_number, frame_count)
            groups[detection.frame_index].append(detection)
    return {frame: tuple(items) for frame, items in groups.items()}


def _parse_detection_row(
    row: dict[str, str], line_number: int, frame_count: int
) -> RecordedDetection:
    try:
        frame_index = int(row["source_frame_index"])
        class_id = int(row["class_id"])
        confidence = float(row["confidence"])
        bbox = tuple(float(row[field]) for field in ("x1", "y1", "x2", "y2"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"detections.csv line {line_number} contains an invalid value") from exc
    if not 1 <= frame_index <= frame_count or class_id != 0:
        raise ValueError(f"detections.csv line {line_number} has an invalid frame or class")
    if not 0.0 <= confidence <= 1.0 or bbox[2] < bbox[0] or bbox[3] < bbox[1]:
        raise ValueError(f"detections.csv line {line_number} has an invalid confidence or bbox")
    return RecordedDetection(frame_index, bbox, confidence)


def _drop_ignored_predictions(
    predictions: tuple[RecordedDetection, ...],
    regions: tuple[IgnoredRegion, ...],
    threshold: float,
) -> tuple[tuple[RecordedDetection, ...], int]:
    kept = tuple(
        prediction
        for prediction in predictions
        if not any(_overlap_fraction(prediction.bbox_xyxy, region.bbox_xyxy) >= threshold for region in regions)
    )
    return kept, len(predictions) - len(kept)


def _matched_ground_truth_indices(
    predictions: tuple[RecordedDetection, ...],
    ground_truth: tuple[PersonGroundTruth, ...],
    threshold: float,
) -> frozenset[int]:
    adjacency = [
        [
            index
            for index, target in enumerate(ground_truth)
            if _iou(item.bbox_xyxy, target.bbox_xyxy) >= threshold
        ]
        for item in predictions
    ]
    matched_prediction: dict[int, int] = {}

    def assign(prediction_index: int, seen: set[int]) -> bool:
        for target_index in adjacency[prediction_index]:
            if target_index in seen:
                continue
            seen.add(target_index)
            previous = matched_prediction.get(target_index)
            if previous is None or assign(previous, seen):
                matched_prediction[target_index] = prediction_index
                return True
        return False

    for index in range(len(predictions)):
        assign(index, set())
    return frozenset(matched_prediction)


def _iou(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    intersection = _intersection_area(first, second)
    first_area = _area(first)
    second_area = _area(second)
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def _overlap_fraction(box: tuple[float, ...], region: tuple[float, ...]) -> float:
    area = _area(box)
    return _intersection_area(box, region) / area if area > 0 else 0.0


def _intersection_area(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    width = max(0.0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    return width * height


def _area(box: tuple[float, ...]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _validate_threshold(value: float, name: str) -> None:
    if not 0.0 < value <= 1.0:
        raise ValueError(f"{name} must be greater than zero and at most one")


def _validate_confidence(value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("minimum_confidence must be a number between zero and one")
    if not 0.0 <= value <= 1.0:
        raise ValueError("minimum_confidence must be a number between zero and one")
