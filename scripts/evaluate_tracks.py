"""Evaluate one recorded Phase 1A tracks.csv with official TrackEval metrics."""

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

from uav_tracking.person_search.ground_truth import load_visdrone_person_ground_truth  # noqa: E402
from uav_tracking.person_search.tracking_evaluation import evaluate_recorded_tracks  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate person tracks using official TrackEval HOTA, CLEAR, and Identity metrics."
    )
    parser.add_argument("--tracks", type=Path, required=True)
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--expected-frame-count", type=int, required=True)
    parser.add_argument("--iou-threshold", type=float, default=0.5)
    parser.add_argument("--ignore-overlap-threshold", type=float, default=0.5)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    tracks = args.tracks.resolve()
    ground_truth_path = args.ground_truth.resolve()
    output = args.output.resolve() if args.output else tracks.parent / "tracking_evaluation.json"
    if output.exists():
        raise FileExistsError(f"Tracking evaluation output already exists: {output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"Tracking evaluation output directory does not exist: {output.parent}")
    ground_truth = load_visdrone_person_ground_truth(
        ground_truth_path, expected_frame_count=args.expected_frame_count
    )
    result = evaluate_recorded_tracks(
        tracks,
        ground_truth,
        iou_threshold=args.iou_threshold,
        ignore_overlap_threshold=args.ignore_overlap_threshold,
    )
    payload = {
        "schema_version": 1,
        "tracks": str(tracks),
        "ground_truth": str(ground_truth_path),
        **result.as_dict(),
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    logging.info(
        "[PERSON] tracking evaluation HOTA=%.4f MOTA=%.4f IDF1=%.4f IDSW=%d output=%s",
        result.hota, result.mota, result.idf1, result.identity_switches, output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
