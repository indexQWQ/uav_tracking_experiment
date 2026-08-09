"""Tests for frame-level person detection evaluation."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from uav_tracking.person_search.detection_evaluation import evaluate_recorded_detections
from uav_tracking.person_search.ground_truth import load_visdrone_person_ground_truth


FIELDS = ("source_frame_index", "class_id", "confidence", "x1", "y1", "x2", "y2")


def _counts(item) -> tuple[int, int, int]:
    return item.ground_truth_boxes, item.true_positives, item.false_negatives


class DetectionEvaluationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)
        annotation = self.root / "ground_truth.txt"
        annotation.write_text(
            "1,1,0,0,10,10,1,1,0,0\n"
            "1,2,20,0,10,10,1,2,0,0\n"
            "1,0,40,0,10,10,0,0,0,0\n",
            encoding="utf-8",
        )
        self.ground_truth = load_visdrone_person_ground_truth(
            annotation, expected_frame_count=1
        )
        self.detections = self.root / "detections.csv"

    def test_calculates_precision_recall_and_drops_ignored_predictions(self) -> None:
        self._write_detections(
            [
                (1, 0, 0.9, 0, 0, 10, 10),
                (1, 0, 0.8, 20, 0, 30, 10),
                (1, 0, 0.7, 40, 0, 50, 10),
                (1, 0, 0.6, 60, 0, 70, 10),
            ]
        )

        result = evaluate_recorded_detections(self.detections, self.ground_truth)

        self.assertEqual(2, result.true_positives)
        self.assertEqual(1, result.false_positives)
        self.assertEqual(0, result.false_negatives)
        self.assertEqual(1, result.ignored_predictions)
        self.assertAlmostEqual(2 / 3, result.precision)
        self.assertEqual(1.0, result.recall)
        self.assertAlmostEqual(0.8, result.f1)

    def test_enforces_one_to_one_matching_for_duplicate_predictions(self) -> None:
        self._write_detections(
            [(1, 0, 0.9, 0, 0, 10, 10), (1, 0, 0.8, 0, 0, 10, 10)]
        )

        result = evaluate_recorded_detections(self.detections, self.ground_truth)

        self.assertEqual(1, result.true_positives)
        self.assertEqual(1, result.false_positives)
        self.assertEqual(1, result.false_negatives)

    def test_maximizes_match_count_before_total_iou(self) -> None:
        annotation = self.root / "cardinality_ground_truth.txt"
        annotation.write_text(
            "1,1,0,0,10,10,1,1,0,0\n"
            "1,2,5,0,10,10,1,1,0,0\n",
            encoding="utf-8",
        )
        ground_truth = load_visdrone_person_ground_truth(
            annotation, expected_frame_count=1
        )
        self._write_detections(
            [
                (1, 0, 0.9, 2.5, 0, 12.5, 10),
                (1, 0, 0.8, 0, 0, 10, 10),
            ]
        )

        result = evaluate_recorded_detections(self.detections, ground_truth)

        self.assertEqual(2, result.true_positives)
        self.assertEqual(0, result.false_positives)
        self.assertEqual(0, result.false_negatives)

    def test_reports_recall_by_height_occlusion_and_truncation(self) -> None:
        annotation = self.root / "breakdown_ground_truth.txt"
        annotation.write_text(
            "1,1,0,0,10,30,1,1,0,0\n"
            "1,2,20,0,20,40,1,1,1,1\n"
            "1,3,50,0,30,61,1,2,2,2\n",
            encoding="utf-8",
        )
        ground_truth = load_visdrone_person_ground_truth(
            annotation, expected_frame_count=1
        )
        self._write_detections(
            [
                (1, 0, 0.9, 0, 0, 10, 30),
                (1, 0, 0.8, 50, 0, 80, 61),
            ]
        )

        result = evaluate_recorded_detections(self.detections, ground_truth)

        height = {item.group: item for item in result.recall_by_bbox_height}
        self.assertEqual(1.0, height["height_le_30_px"].recall)
        self.assertEqual(0.0, height["height_gt_30_le_60_px"].recall)
        self.assertEqual(1.0, height["height_gt_60_px"].recall)
        occlusion = {item.group: item for item in result.recall_by_occlusion}
        self.assertEqual((1, 1, 0), _counts(occlusion["occlusion_0"]))
        self.assertEqual((1, 0, 1), _counts(occlusion["occlusion_1"]))
        self.assertEqual((1, 1, 0), _counts(occlusion["occlusion_2"]))
        truncation = {item.group: item for item in result.recall_by_truncation}
        self.assertEqual((1, 1, 0), _counts(truncation["truncation_0"]))
        self.assertEqual((1, 0, 1), _counts(truncation["truncation_1"]))
        self.assertEqual((1, 1, 0), _counts(truncation["truncation_2"]))

    def test_filters_recorded_detections_by_minimum_confidence(self) -> None:
        self._write_detections(
            [
                (1, 0, 0.4, 0, 0, 10, 10),
                (1, 0, 0.8, 20, 0, 30, 10),
                (1, 0, 0.2, 60, 0, 70, 10),
            ]
        )

        result = evaluate_recorded_detections(
            self.detections, self.ground_truth, minimum_confidence=0.5
        )

        self.assertEqual(3, result.recorded_prediction_boxes)
        self.assertEqual(2, result.confidence_filtered_predictions)
        self.assertEqual(1, result.prediction_boxes)
        self.assertEqual(1, result.true_positives)
        self.assertEqual(0, result.false_positives)
        self.assertEqual(1, result.false_negatives)

    def test_rejects_missing_columns_and_invalid_thresholds(self) -> None:
        self.detections.write_text("source_frame_index,x1\n1,0\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing required"):
            evaluate_recorded_detections(self.detections, self.ground_truth)

        self._write_detections([])
        with self.assertRaisesRegex(ValueError, "iou_threshold"):
            evaluate_recorded_detections(
                self.detections, self.ground_truth, iou_threshold=0.0
            )
        with self.assertRaisesRegex(ValueError, "minimum_confidence"):
            evaluate_recorded_detections(
                self.detections, self.ground_truth, minimum_confidence=1.1
            )

    def _write_detections(self, rows: list[tuple[object, ...]]) -> None:
        with self.detections.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()
