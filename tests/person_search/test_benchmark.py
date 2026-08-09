"""Tests for Phase 1A benchmark matrix planning and resumable reporting."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from uav_tracking.person_search.benchmark import (
    DEFAULT_BENCHMARK_PATH,
    BenchmarkDefinition,
    BenchmarkJob,
    BenchmarkSequence,
    BenchmarkTracker,
    build_benchmark_report,
    inspect_job_directory,
    load_benchmark_definition,
    plan_benchmark_jobs,
    write_benchmark_report,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class BenchmarkDefinitionTests(unittest.TestCase):
    def test_repository_manifest_is_a_six_by_seven_960_matrix(self) -> None:
        definition = load_benchmark_definition(
            DEFAULT_BENCHMARK_PATH, project_root=PROJECT_ROOT
        )
        jobs = plan_benchmark_jobs(definition)

        self.assertEqual(6, len(definition.sequences))
        self.assertEqual(7, len(definition.trackers))
        self.assertEqual(42, len(jobs))
        self.assertEqual(42, len({job.experiment_name for job in jobs}))
        self.assertNotIn(
            "uav0000268_05773", {sequence.name for sequence in definition.sequences}
        )
        self.assertTrue(all(item.minimum_confidence == 0.1 for item in definition.sequences))
        self.assertEqual(
            "phase1a_visdrone_mot_val_imgsz960__uav0000086_00000__bytetrack",
            jobs[0].experiment_name,
        )


class BenchmarkStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.output = Path(self._temporary_directory.name) / "run"

    def test_classifies_pending_complete_and_evaluation_ready_outputs(self) -> None:
        self.assertEqual("pending", inspect_job_directory(self.output))
        self.output.mkdir()
        for name in ("summary.json", "detections.csv", "tracks.csv"):
            (self.output / name).write_text("{}", encoding="utf-8")
        self.assertEqual("needs_evaluation", inspect_job_directory(self.output))
        for name in ("detection_evaluation.json", "tracking_evaluation.json"):
            (self.output / name).write_text("{}", encoding="utf-8")
        self.assertEqual("complete", inspect_job_directory(self.output))

    def test_rejects_partially_recorded_tracking_outputs(self) -> None:
        self.output.mkdir()
        (self.output / "summary.json").write_text("{}", encoding="utf-8")

        self.assertEqual("inconsistent", inspect_job_directory(self.output))


class BenchmarkReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)
        self.tracker = BenchmarkTracker("bytetrack", self.root / "bytetrack.yaml", False)
        self.first = self._sequence("first")
        self.second = self._sequence("second")
        self.definition = BenchmarkDefinition(
            name="unit_benchmark",
            config_path=self.root / "benchmark.yaml",
            project_root=self.root,
            sequences=(self.first, self.second),
            trackers=(self.tracker,),
            iou_threshold=0.5,
            ignore_overlap_threshold=0.5,
        )
        self.jobs = plan_benchmark_jobs(self.definition)

    def test_builds_partial_report_and_count_based_tracker_aggregate(self) -> None:
        self._write_complete_result(self.jobs[0])

        report, rows = build_benchmark_report(self.definition, self.jobs)
        aggregate = report["tracker_aggregates"][0]

        self.assertEqual({"complete": 1, "pending": 1}, self._nonzero_counts(report))
        self.assertEqual(["complete", "pending"], [row["status"] for row in rows])
        self.assertFalse(aggregate["complete"])
        self.assertEqual(1, aggregate["sequences_completed"])
        self.assertAlmostEqual(10.0, aggregate["weighted_fps"])
        self.assertAlmostEqual(0.4, aggregate["macro_hota"])
        self.assertAlmostEqual(0.68, aggregate["micro_mota"])
        self.assertAlmostEqual(80 / 130, aggregate["micro_idf1"])
        self.assertEqual(2, aggregate["identity_switches"])

    def test_writes_json_and_csv_reports(self) -> None:
        self._write_complete_result(self.jobs[0])

        json_path, csv_path = write_benchmark_report(self.definition, self.jobs)

        self.assertTrue(json_path.is_file())
        self.assertTrue(csv_path.is_file())
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual("unit_benchmark", payload["benchmark"])
        self.assertEqual(2, len(payload["jobs"]))
        self.assertEqual(3, len(csv_path.read_text(encoding="utf-8").splitlines()))

    def test_rejects_results_from_a_different_tracker_config(self) -> None:
        self._write_complete_result(self.jobs[0], tracker_path=self.root / "wrong.yaml")

        with self.assertRaisesRegex(RuntimeError, "tracker_config does not match"):
            build_benchmark_report(self.definition, self.jobs)

    def _sequence(self, name: str) -> BenchmarkSequence:
        return BenchmarkSequence(
            name=name,
            experiment_config=self.root / f"{name}.yaml",
            source=self.root / name,
            ground_truth=self.root / f"{name}.txt",
            expected_frame_count=100,
            minimum_confidence=0.1,
        )

    def _write_complete_result(self, job: BenchmarkJob, tracker_path: Path | None = None) -> None:
        job.output_directory.mkdir(parents=True)
        (job.output_directory / "detections.csv").write_text("frame_index\n", encoding="utf-8")
        (job.output_directory / "tracks.csv").write_text("frame_index\n", encoding="utf-8")
        self._write_json(
            job.output_directory / "summary.json",
            {
                "experiment_config": str(job.sequence.experiment_config),
                "tracker_config": str(tracker_path or job.tracker.path),
                "save_video": False,
                "frames_processed": 100,
                "warmup_frames_excluded": 10,
                "fps": 10.0,
            },
        )
        self._write_json(
            job.output_directory / "detection_evaluation.json",
            {
                "ground_truth": str(job.sequence.ground_truth),
                "precision": 0.5,
                "recall": 0.6,
                "f1": 6 / 11,
            },
        )
        self._write_json(
            job.output_directory / "tracking_evaluation.json",
            {
                "ground_truth": str(job.sequence.ground_truth),
                "hota": 0.4,
                "mota": 0.68,
                "idf1": 80 / 130,
                "identity_switches": 2,
                "ground_truth_detections": 100,
                "clear_false_positives": 10,
                "clear_false_negatives": 20,
                "identity_true_positives": 40,
                "identity_false_positives": 30,
                "identity_false_negatives": 20,
            },
        )

    @staticmethod
    def _write_json(path: Path, payload: dict[str, object]) -> None:
        path.write_text(json.dumps(payload), encoding="utf-8")

    @staticmethod
    def _nonzero_counts(report: dict[str, object]) -> dict[str, int]:
        return {key: value for key, value in report["status_counts"].items() if value}


if __name__ == "__main__":
    unittest.main()
