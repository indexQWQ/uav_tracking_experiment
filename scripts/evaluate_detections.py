"""Evaluate one recorded Phase 1A detection CSV against VisDrone Ground Truth."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from uav_tracking.person_search.detection_evaluation import evaluate_recorded_detections  # noqa: E402
from uav_tracking.person_search.ground_truth import load_visdrone_person_ground_truth  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate recorded person detections at one IoU operating point."
    )
    parser.add_argument("--detections", type=Path, required=True)
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--expected-frame-count", type=int, required=True)
    parser.add_argument("--iou-threshold", type=float, default=0.5)
    parser.add_argument("--ignore-overlap-threshold", type=float, default=0.5)
    parser.add_argument("--minimum-confidence", type=float, default=0.0)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    detections = args.detections.resolve()
    ground_truth_path = args.ground_truth.resolve()
    output = (
        args.output.resolve()
        if args.output is not None
        else detections.parent / "detection_evaluation.json"
    )
    if output.exists():
        raise FileExistsError(f"Evaluation output already exists: {output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"Evaluation output directory does not exist: {output.parent}")

    ground_truth = load_visdrone_person_ground_truth(
        ground_truth_path, expected_frame_count=args.expected_frame_count
    )
    result = evaluate_recorded_detections(
        detections,
        ground_truth,
        iou_threshold=args.iou_threshold,
        ignore_overlap_threshold=args.ignore_overlap_threshold,
        minimum_confidence=args.minimum_confidence,
    )
    payload = {
        "schema_version": 3,
        "detections": str(detections),
        "ground_truth": str(ground_truth_path),
        **result.as_dict(),
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    logging.info(
        "[PERSON] detection evaluation min_conf=%.3f tp=%d fp=%d fn=%d "
        "precision=%.4f recall=%.4f output=%s",
        result.minimum_confidence,
        result.true_positives,
        result.false_positives,
        result.false_negatives,
        result.precision,
        result.recall,
        output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
