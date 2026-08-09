"""Render Ground Truth and two recorded person detectors side by side."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import cv2


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from uav_tracking.person_search.ground_truth import (  # noqa: E402
    load_visdrone_person_ground_truth,
)


Box = tuple[float, float, float, float]
Detection = tuple[Box, float]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a three-panel person detector comparison video."
    )
    parser.add_argument("--source", type=Path, required=True, help="Numbered JPG directory.")
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--baseline-detections", type=Path, required=True)
    parser.add_argument("--candidate-detections", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-frame-count", type=int, required=True)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--panel-width", type=int, default=640)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    _validate_args(args)
    images = _numbered_jpgs(args.source.resolve())
    if len(images) != args.expected_frame_count:
        raise ValueError(
            f"Expected {args.expected_frame_count} JPG frames, found {len(images)}"
        )

    ground_truth = load_visdrone_person_ground_truth(
        args.ground_truth, expected_frame_count=args.expected_frame_count
    )
    baseline = _load_detections(args.baseline_detections.resolve(), args.expected_frame_count)
    candidate = _load_detections(args.candidate_detections.resolve(), args.expected_frame_count)

    first = cv2.imread(str(images[0]))
    if first is None:
        raise RuntimeError(f"Unable to read source frame: {images[0]}")
    source_height, source_width = first.shape[:2]
    panel_width = args.panel_width
    panel_height = round(source_height * panel_width / source_width)
    output_size = (panel_width * 3, panel_height)

    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite comparison video: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(output), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, output_size
    )
    if not writer.isOpened():
        raise RuntimeError(f"Unable to open comparison video writer: {output}")

    try:
        for frame_number, image_path in enumerate(images, 1):
            frame = cv2.imread(str(image_path))
            if frame is None:
                raise RuntimeError(f"Unable to read source frame: {image_path}")
            if frame.shape[:2] != (source_height, source_width):
                raise ValueError(f"Source frame size changed: {image_path}")

            gt_boxes = tuple(
                item.bbox_xyxy for item in ground_truth.persons_by_frame.get(frame_number, ())
            )
            baseline_boxes = tuple(item[0] for item in baseline.get(frame_number, ()))
            candidate_boxes = tuple(item[0] for item in candidate.get(frame_number, ()))
            panels = (
                _panel(frame, gt_boxes, "Ground Truth", (80, 220, 80), panel_width, panel_height),
                _panel(
                    frame,
                    baseline_boxes,
                    "visdrone_person.pt | 960",
                    (0, 220, 255),
                    panel_width,
                    panel_height,
                ),
                _panel(
                    frame,
                    candidate_boxes,
                    "train_visdrone_person_mot_960.pt | 960",
                    (80, 80, 255),
                    panel_width,
                    panel_height,
                ),
            )
            combined = cv2.hconcat(panels)
            cv2.putText(
                combined,
                f"frame {frame_number}/{args.expected_frame_count} | detections only; no tracker IDs",
                (12, panel_height - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )
            writer.write(combined)
    finally:
        writer.release()

    print(f"[PERSON] comparison frames={len(images)} size={output_size[0]}x{output_size[1]}")
    print(f"[PERSON] comparison output={output}")
    return 0


def _validate_args(args: argparse.Namespace) -> None:
    if args.expected_frame_count < 1:
        raise ValueError("expected-frame-count must be positive")
    if args.fps <= 0:
        raise ValueError("fps must be positive")
    if args.panel_width < 160:
        raise ValueError("panel-width must be at least 160")
    if not args.source.is_dir():
        raise FileNotFoundError(f"Source directory does not exist: {args.source}")
    for path in (args.ground_truth, args.baseline_detections, args.candidate_detections):
        if not path.is_file():
            raise FileNotFoundError(f"Required comparison input does not exist: {path}")


def _numbered_jpgs(source: Path) -> list[Path]:
    images = list(source.glob("*.jpg"))
    try:
        return sorted(images, key=lambda path: int(path.stem))
    except ValueError as exc:
        raise ValueError(f"Source contains a non-numeric JPG filename: {source}") from exc


def _load_detections(path: Path, expected_frame_count: int) -> dict[int, tuple[Detection, ...]]:
    grouped: defaultdict[int, list[Detection]] = defaultdict(list)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"source_frame_index", "confidence", "x1", "y1", "x2", "y2"}
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Detection CSV is missing columns {sorted(missing)}: {path}")
        for row_number, row in enumerate(reader, 2):
            try:
                frame_number = int(row["source_frame_index"])
                confidence = float(row["confidence"])
                box = tuple(float(row[field]) for field in ("x1", "y1", "x2", "y2"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid detection row {row_number}: {path}") from exc
            if not 1 <= frame_number <= expected_frame_count:
                raise ValueError(f"Detection row {row_number} has an invalid source frame index")
            grouped[frame_number].append((box, confidence))
    return {frame: tuple(items) for frame, items in grouped.items()}


def _panel(
    source: object,
    boxes: tuple[Box, ...],
    label: str,
    color: tuple[int, int, int],
    width: int,
    height: int,
) -> object:
    source_height, source_width = source.shape[:2]
    panel = cv2.resize(source, (width, height), interpolation=cv2.INTER_AREA)
    scale_x = width / source_width
    scale_y = height / source_height
    for x1, y1, x2, y2 in boxes:
        top_left = (round(x1 * scale_x), round(y1 * scale_y))
        bottom_right = (round(x2 * scale_x), round(y2 * scale_y))
        cv2.rectangle(panel, top_left, bottom_right, color, 2, cv2.LINE_AA)
    cv2.rectangle(panel, (0, 0), (width, 34), (0, 0, 0), -1)
    cv2.putText(
        panel,
        f"{label} | boxes={len(boxes)}",
        (10, 23),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        color,
        2,
        cv2.LINE_AA,
    )
    return panel


if __name__ == "__main__":
    raise SystemExit(main())
