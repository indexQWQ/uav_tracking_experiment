from __future__ import annotations

import csv
from pathlib import Path

import pytest

from uav_tracking.person_search.ground_truth import load_visdrone_person_ground_truth
from uav_tracking.person_search.tracking_evaluation import evaluate_recorded_tracks


TRACK_FIELDS = (
    "frame_index", "source_frame_index", "timestamp_seconds", "track_id", "class_id",
    "confidence", "x1", "y1", "x2", "y2",
)


def _write_ground_truth(path: Path, rows: list[str]) -> None:
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _write_tracks(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=TRACK_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def _track(frame: int, track_id: int, bbox: tuple[int, int, int, int]) -> dict[str, object]:
    return {
        "frame_index": frame - 1, "source_frame_index": frame,
        "timestamp_seconds": (frame - 1) / 30, "track_id": track_id,
        "class_id": 0, "confidence": 0.9,
        "x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3],
    }


def test_perfect_track_has_perfect_identity_metrics(tmp_path: Path) -> None:
    gt_path, tracks_path = tmp_path / "gt.txt", tmp_path / "tracks.csv"
    _write_ground_truth(gt_path, ["1,7,10,20,30,40,1,1,0,0", "2,7,12,20,30,40,1,1,0,0"])
    _write_tracks(tracks_path, [_track(1, 3, (10, 20, 40, 60)), _track(2, 3, (12, 20, 42, 60))])
    gt = load_visdrone_person_ground_truth(gt_path, expected_frame_count=2)

    result = evaluate_recorded_tracks(tracks_path, gt)

    assert result.hota == pytest.approx(1.0)
    assert result.mota == pytest.approx(1.0)
    assert result.idf1 == pytest.approx(1.0)
    assert result.identity_switches == 0
    assert result.clear_true_positives == 2


def test_changed_tracker_id_counts_identity_switch(tmp_path: Path) -> None:
    gt_path, tracks_path = tmp_path / "gt.txt", tmp_path / "tracks.csv"
    _write_ground_truth(gt_path, ["1,7,10,20,30,40,1,1,0,0", "2,7,10,20,30,40,1,1,0,0"])
    _write_tracks(tracks_path, [_track(1, 3, (10, 20, 40, 60)), _track(2, 4, (10, 20, 40, 60))])
    gt = load_visdrone_person_ground_truth(gt_path, expected_frame_count=2)

    result = evaluate_recorded_tracks(tracks_path, gt)

    assert result.identity_switches == 1
    assert result.mota == pytest.approx(0.5)
    assert result.idf1 == pytest.approx(0.5)
    assert result.association_accuracy == pytest.approx(0.5)


def test_track_inside_ignored_region_is_excluded(tmp_path: Path) -> None:
    gt_path, tracks_path = tmp_path / "gt.txt", tmp_path / "tracks.csv"
    _write_ground_truth(gt_path, ["1,0,10,20,30,40,0,0,0,0"])
    _write_tracks(tracks_path, [_track(1, 3, (10, 20, 40, 60))])
    gt = load_visdrone_person_ground_truth(gt_path, expected_frame_count=1)

    result = evaluate_recorded_tracks(tracks_path, gt)

    assert result.recorded_track_detections == 1
    assert result.ignored_track_detections == 1
    assert result.evaluated_track_detections == 0
    assert result.clear_false_positives == 0


def test_duplicate_track_id_in_one_frame_is_rejected(tmp_path: Path) -> None:
    gt_path, tracks_path = tmp_path / "gt.txt", tmp_path / "tracks.csv"
    _write_ground_truth(gt_path, ["1,7,10,20,30,40,1,1,0,0"])
    _write_tracks(tracks_path, [_track(1, 3, (10, 20, 40, 60)), _track(1, 3, (50, 20, 80, 60))])
    gt = load_visdrone_person_ground_truth(gt_path, expected_frame_count=1)

    with pytest.raises(ValueError, match="duplicates Track ID"):
        evaluate_recorded_tracks(tracks_path, gt)
