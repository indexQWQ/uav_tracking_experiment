"""Evaluate Phase 1A person tracks with the official TrackEval metrics."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import trackeval

from uav_tracking.person_search.ground_truth import (
    PERSON_CATEGORY_IDS,
    IgnoredRegion,
    PersonGroundTruth,
    VisDroneSequenceGroundTruth,
)


@dataclass(frozen=True)
class RecordedPersonTrack:
    """One temporary person Track ID recorded for a source frame."""

    frame_index: int
    track_id: int
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class HotaThresholdResult:
    """Official HOTA components at one localization threshold."""

    threshold: float
    hota: float
    detection_accuracy: float
    association_accuracy: float
    localization_accuracy: float


@dataclass(frozen=True)
class TrackingEvaluation:
    """Official TrackEval results under the project person-only protocol."""

    protocol: str
    metric_library: str
    metric_library_version: str
    person_category_ids: tuple[int, ...]
    clear_identity_iou_threshold: float
    ignore_overlap_threshold: float
    frames_evaluated: int
    ground_truth_detections: int
    ground_truth_ids: int
    recorded_track_detections: int
    ignored_track_detections: int
    evaluated_track_detections: int
    evaluated_track_ids: int
    hota: float
    detection_accuracy: float
    association_accuracy: float
    localization_accuracy: float
    hota_curve: tuple[HotaThresholdResult, ...]
    mota: float
    motp: float
    clear_recall: float
    clear_precision: float
    clear_true_positives: int
    clear_false_positives: int
    clear_false_negatives: int
    identity_switches: int
    fragmentations: int
    mostly_tracked: int
    partially_tracked: int
    mostly_lost: int
    idf1: float
    identity_precision: float
    identity_recall: float
    identity_true_positives: int
    identity_false_positives: int
    identity_false_negatives: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable result mapping."""

        return asdict(self)


def evaluate_recorded_tracks(
    tracks_path: str | Path,
    ground_truth: VisDroneSequenceGroundTruth,
    *,
    iou_threshold: float = 0.5,
    ignore_overlap_threshold: float = 0.5,
) -> TrackingEvaluation:
    """Evaluate one tracks.csv using HOTA, CLEAR MOT, and Identity metrics."""

    _validate_threshold(iou_threshold, "iou_threshold")
    _validate_threshold(ignore_overlap_threshold, "ignore_overlap_threshold")
    recorded_count, recorded = _load_recorded_tracks(tracks_path, ground_truth.frame_count)
    tracks, ignored_count = _drop_ignored_tracks(
        recorded, ground_truth, ignore_overlap_threshold
    )
    data = _trackeval_sequence_data(tracks, ground_truth)
    hota_result = trackeval.metrics.HOTA().eval_sequence(data)
    clear_result = trackeval.metrics.CLEAR(
        {"THRESHOLD": iou_threshold, "PRINT_CONFIG": False}
    ).eval_sequence(data)
    identity_result = trackeval.metrics.Identity(
        {"THRESHOLD": iou_threshold, "PRINT_CONFIG": False}
    ).eval_sequence(data)
    return _evaluation_result(
        data,
        recorded_count,
        ignored_count,
        iou_threshold,
        ignore_overlap_threshold,
        hota_result,
        clear_result,
        identity_result,
    )


def _load_recorded_tracks(
    path: str | Path, frame_count: int
) -> tuple[int, dict[int, tuple[RecordedPersonTrack, ...]]]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Recorded tracks do not exist: {source}")
    groups: dict[int, list[RecordedPersonTrack]] = {}
    with source.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "source_frame_index", "track_id", "class_id", "confidence",
            "x1", "y1", "x2", "y2",
        }
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("tracks.csv is missing required columns")
        for line_number, row in enumerate(reader, 2):
            track = _parse_track_row(row, line_number, frame_count)
            frame_tracks = groups.setdefault(track.frame_index, [])
            if any(item.track_id == track.track_id for item in frame_tracks):
                raise ValueError(
                    f"tracks.csv line {line_number} duplicates Track ID "
                    f"{track.track_id} in frame {track.frame_index}"
                )
            frame_tracks.append(track)
    return sum(len(items) for items in groups.values()), {
        frame: tuple(items) for frame, items in groups.items()
    }


def _parse_track_row(
    row: dict[str, str], line_number: int, frame_count: int
) -> RecordedPersonTrack:
    try:
        frame_index = int(row["source_frame_index"])
        track_id = int(row["track_id"])
        class_id = int(row["class_id"])
        confidence = float(row["confidence"])
        bbox = tuple(float(row[field]) for field in ("x1", "y1", "x2", "y2"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"tracks.csv line {line_number} contains an invalid value") from exc
    valid_bbox = all(np.isfinite(value) for value in bbox) and bbox[2] > bbox[0] and bbox[3] > bbox[1]
    if not 1 <= frame_index <= frame_count or track_id < 1 or class_id != 0:
        raise ValueError(f"tracks.csv line {line_number} has an invalid frame, Track ID, or class")
    if not np.isfinite(confidence) or not 0.0 <= confidence <= 1.0 or not valid_bbox:
        raise ValueError(f"tracks.csv line {line_number} has an invalid confidence or bbox")
    return RecordedPersonTrack(frame_index, track_id, bbox, confidence)


def _drop_ignored_tracks(
    tracks: dict[int, tuple[RecordedPersonTrack, ...]],
    ground_truth: VisDroneSequenceGroundTruth,
    threshold: float,
) -> tuple[dict[int, tuple[RecordedPersonTrack, ...]], int]:
    kept: dict[int, tuple[RecordedPersonTrack, ...]] = {}
    ignored_count = 0
    for frame_index, items in tracks.items():
        regions = ground_truth.ignored_regions_by_frame.get(frame_index, ())
        frame_kept = tuple(
            item
            for item in items
            if not any(_overlap_fraction(item.bbox_xyxy, region.bbox_xyxy) >= threshold for region in regions)
        )
        kept[frame_index] = frame_kept
        ignored_count += len(items) - len(frame_kept)
    return kept, ignored_count


def _trackeval_sequence_data(
    tracks: dict[int, tuple[RecordedPersonTrack, ...]],
    ground_truth: VisDroneSequenceGroundTruth,
) -> dict[str, object]:
    gt_id_map = _identity_map(ground_truth.unique_person_track_ids)
    tracker_ids = {item.track_id for items in tracks.values() for item in items}
    tracker_id_map = _identity_map(tracker_ids)
    gt_ids_by_frame: list[np.ndarray] = []
    tracker_ids_by_frame: list[np.ndarray] = []
    similarities: list[np.ndarray] = []
    for frame_index in range(1, ground_truth.frame_count + 1):
        targets = tuple(
            item for item in ground_truth.persons_by_frame.get(frame_index, ())
            if item.category_id in PERSON_CATEGORY_IDS
        )
        _validate_unique_ground_truth_ids(targets, frame_index)
        frame_tracks = tracks.get(frame_index, ())
        gt_ids_by_frame.append(np.asarray([gt_id_map[item.track_id] for item in targets], dtype=int))
        tracker_ids_by_frame.append(
            np.asarray([tracker_id_map[item.track_id] for item in frame_tracks], dtype=int)
        )
        similarities.append(_pairwise_iou(targets, frame_tracks))
    return {
        "num_timesteps": ground_truth.frame_count,
        "num_gt_ids": len(gt_id_map),
        "num_tracker_ids": len(tracker_id_map),
        "num_gt_dets": sum(len(items) for items in gt_ids_by_frame),
        "num_tracker_dets": sum(len(items) for items in tracker_ids_by_frame),
        "gt_ids": gt_ids_by_frame,
        "tracker_ids": tracker_ids_by_frame,
        "similarity_scores": similarities,
    }


def _identity_map(identities: object) -> dict[int, int]:
    return {identity: index for index, identity in enumerate(sorted(identities))}


def _validate_unique_ground_truth_ids(
    targets: tuple[PersonGroundTruth, ...], frame_index: int
) -> None:
    identities = [item.track_id for item in targets]
    if len(identities) != len(set(identities)):
        raise ValueError(f"Ground Truth duplicates a person Track ID in frame {frame_index}")


def _pairwise_iou(
    targets: tuple[PersonGroundTruth, ...], tracks: tuple[RecordedPersonTrack, ...]
) -> np.ndarray:
    similarities = np.zeros((len(targets), len(tracks)), dtype=float)
    for target_index, target in enumerate(targets):
        for track_index, track in enumerate(tracks):
            similarities[target_index, track_index] = _iou(target.bbox_xyxy, track.bbox_xyxy)
    return similarities


def _evaluation_result(
    data: dict[str, object],
    recorded_count: int,
    ignored_count: int,
    iou_threshold: float,
    ignore_overlap_threshold: float,
    hota: dict[str, object],
    clear: dict[str, object],
    identity: dict[str, object],
) -> TrackingEvaluation:
    thresholds = trackeval.metrics.HOTA().array_labels
    curve = tuple(
        HotaThresholdResult(
            float(threshold), float(hota["HOTA"][index]), float(hota["DetA"][index]),
            float(hota["AssA"][index]), float(hota["LocA"][index]),
        )
        for index, threshold in enumerate(thresholds)
    )
    return TrackingEvaluation(
        protocol="project_person_categories_1_2_trackeval",
        metric_library="TrackEval", metric_library_version=trackeval.__version__,
        person_category_ids=tuple(sorted(PERSON_CATEGORY_IDS)),
        clear_identity_iou_threshold=iou_threshold,
        ignore_overlap_threshold=ignore_overlap_threshold,
        frames_evaluated=int(data["num_timesteps"]),
        ground_truth_detections=int(data["num_gt_dets"]), ground_truth_ids=int(data["num_gt_ids"]),
        recorded_track_detections=recorded_count, ignored_track_detections=ignored_count,
        evaluated_track_detections=int(data["num_tracker_dets"]),
        evaluated_track_ids=int(data["num_tracker_ids"]),
        hota=float(np.mean(hota["HOTA"])), detection_accuracy=float(np.mean(hota["DetA"])),
        association_accuracy=float(np.mean(hota["AssA"])),
        localization_accuracy=float(np.mean(hota["LocA"])), hota_curve=curve,
        mota=float(clear["MOTA"]), motp=float(clear["MOTP"]),
        clear_recall=float(clear["CLR_Re"]), clear_precision=float(clear["CLR_Pr"]),
        clear_true_positives=int(clear["CLR_TP"]), clear_false_positives=int(clear["CLR_FP"]),
        clear_false_negatives=int(clear["CLR_FN"]), identity_switches=int(clear["IDSW"]),
        fragmentations=int(clear["Frag"]), mostly_tracked=int(clear["MT"]),
        partially_tracked=int(clear["PT"]), mostly_lost=int(clear["ML"]),
        idf1=float(identity["IDF1"]), identity_precision=float(identity["IDP"]),
        identity_recall=float(identity["IDR"]), identity_true_positives=int(identity["IDTP"]),
        identity_false_positives=int(identity["IDFP"]), identity_false_negatives=int(identity["IDFN"]),
    )


def _iou(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    intersection = _intersection_area(first, second)
    union = _area(first) + _area(second) - intersection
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
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 < value <= 1.0:
        raise ValueError(f"{name} must be a number greater than zero and at most one")
