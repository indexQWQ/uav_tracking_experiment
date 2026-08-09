"""Tests for VisDrone person Ground Truth loading."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uav_tracking.person_search.ground_truth import load_visdrone_person_ground_truth


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DENSE_ANNOTATION = (
    PROJECT_ROOT
    / "data"
    / "input"
    / "VisDrone2019-VID-test-dev"
    / "annotations"
    / "uav0000073_04464_v.txt"
)


class VisDroneGroundTruthTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.path = Path(self._temporary_directory.name) / "sequence.txt"

    def test_separates_persons_ignored_regions_and_other_objects(self) -> None:
        self.path.write_text(
            "1,7,10,20,30,40,1,1,0,0\n"
            "1,8,50,60,10,20,1,2,1,2\n"
            "1,0,100,110,20,30,0,0,0,0\n"
            "2,0,120,130,20,30,1,11,0,0\n"
            "2,9,5,6,7,8,1,4,0,0\n",
            encoding="utf-8",
        )

        loaded = load_visdrone_person_ground_truth(self.path, expected_frame_count=2)

        self.assertEqual(2, loaded.person_count)
        self.assertEqual(2, loaded.ignored_region_count)
        self.assertEqual(1, loaded.other_object_count)
        self.assertEqual(2, loaded.frame_count)
        self.assertEqual(frozenset({7, 8}), loaded.unique_person_track_ids)
        self.assertEqual((10.0, 20.0, 40.0, 60.0), loaded.persons_by_frame[1][0].bbox_xyxy)
        self.assertEqual(2, loaded.persons_by_frame[1][1].category_id)
        self.assertEqual(2, loaded.persons_by_frame[1][1].occlusion)

    def test_rejects_malformed_rows_and_invalid_values(self) -> None:
        invalid_rows = {
            "columns": "1,2,3\n",
            "integer": "1,2,3,4,5,6,1,person,0,0\n",
            "frame": "3,2,3,4,5,6,1,1,0,0\n",
            "bbox": "1,2,3,4,0,6,1,1,0,0\n",
            "visibility": "1,2,3,4,5,6,1,1,0,3\n",
        }
        for label, row in invalid_rows.items():
            with self.subTest(label=label):
                self.path.write_text(row, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_visdrone_person_ground_truth(self.path, expected_frame_count=2)

    def test_loads_repository_dense_sequence_with_exact_alignment(self) -> None:
        loaded = load_visdrone_person_ground_truth(
            DENSE_ANNOTATION, expected_frame_count=312
        )

        self.assertEqual(34158, loaded.person_count)
        self.assertEqual(324, loaded.ignored_region_count)
        self.assertEqual(186, loaded.other_object_count)
        self.assertEqual(157, len(loaded.unique_person_track_ids))
        self.assertEqual(1, min(loaded.persons_by_frame))
        self.assertEqual(312, max(loaded.persons_by_frame))


if __name__ == "__main__":
    unittest.main()
