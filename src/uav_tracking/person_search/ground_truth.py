"""Read person and ignored-region Ground Truth from VisDrone VID annotations."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


PERSON_CATEGORY_IDS = frozenset({1, 2})
IGNORED_CATEGORY_IDS = frozenset({0, 11})


@dataclass(frozen=True)
class PersonGroundTruth:
    """One annotated person identity in one source frame."""

    frame_index: int
    track_id: int
    bbox_xyxy: tuple[float, float, float, float]
    category_id: int
    truncation: int
    occlusion: int


@dataclass(frozen=True)
class IgnoredRegion:
    """One VisDrone region that must not be treated as a person target."""

    frame_index: int
    bbox_xyxy: tuple[float, float, float, float]


@dataclass(frozen=True)
class VisDroneSequenceGroundTruth:
    """Person targets and ignored regions grouped by one-based source frame number."""

    source_path: Path
    frame_count: int
    persons_by_frame: Mapping[int, tuple[PersonGroundTruth, ...]]
    ignored_regions_by_frame: Mapping[int, tuple[IgnoredRegion, ...]]
    other_object_count: int

    @property
    def person_count(self) -> int:
        return sum(len(items) for items in self.persons_by_frame.values())

    @property
    def ignored_region_count(self) -> int:
        return sum(len(items) for items in self.ignored_regions_by_frame.values())

    @property
    def unique_person_track_ids(self) -> frozenset[int]:
        return frozenset(
            person.track_id
            for items in self.persons_by_frame.values()
            for person in items
        )


def load_visdrone_person_ground_truth(
    path: str | Path, *, expected_frame_count: int | None = None
) -> VisDroneSequenceGroundTruth:
    """Load one VisDrone VID annotation file for the person benchmark."""

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"VisDrone annotation file does not exist: {source}")
    if expected_frame_count is not None and expected_frame_count < 1:
        raise ValueError("expected_frame_count must be positive")

    persons: defaultdict[int, list[PersonGroundTruth]] = defaultdict(list)
    ignored: defaultdict[int, list[IgnoredRegion]] = defaultdict(list)
    other_object_count = 0
    max_frame_index = 0
    for line_number, line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = _parse_row(line, line_number, expected_frame_count)
        max_frame_index = max(max_frame_index, row[0])
        if row[6] == 0 or row[7] in IGNORED_CATEGORY_IDS:
            ignored[row[0]].append(IgnoredRegion(row[0], _xyxy(row)))
        elif row[7] in PERSON_CATEGORY_IDS:
            persons[row[0]].append(
                PersonGroundTruth(row[0], row[1], _xyxy(row), row[7], row[8], row[9])
            )
        else:
            other_object_count += 1

    return VisDroneSequenceGroundTruth(
        source_path=source,
        frame_count=expected_frame_count or max_frame_index,
        persons_by_frame=_freeze_groups(persons),
        ignored_regions_by_frame=_freeze_groups(ignored),
        other_object_count=other_object_count,
    )


def _parse_row(
    line: str, line_number: int, expected_frame_count: int | None
) -> tuple[int, ...]:
    fields = [field.strip() for field in line.split(",")]
    if len(fields) != 10:
        raise ValueError(f"VisDrone annotation line {line_number} must contain 10 columns")
    try:
        row = tuple(int(field) for field in fields)
    except ValueError as exc:
        raise ValueError(f"VisDrone annotation line {line_number} contains a non-integer") from exc
    frame_index, target_id, _, _, width, height, score, category, truncation, occlusion = row
    if frame_index < 1 or (expected_frame_count is not None and frame_index > expected_frame_count):
        raise ValueError(f"VisDrone annotation line {line_number} has an invalid frame index")
    if target_id < 0 or width <= 0 or height <= 0:
        raise ValueError(f"VisDrone annotation line {line_number} has an invalid target or bbox")
    if score not in {0, 1} or not 0 <= category <= 11:
        raise ValueError(f"VisDrone annotation line {line_number} has an invalid score or category")
    if truncation not in {0, 1, 2} or occlusion not in {0, 1, 2}:
        raise ValueError(f"VisDrone annotation line {line_number} has an invalid visibility flag")
    return row


def _xyxy(row: tuple[int, ...]) -> tuple[float, float, float, float]:
    left, top, width, height = row[2], row[3], row[4], row[5]
    return float(left), float(top), float(left + width), float(top + height)


def _freeze_groups(groups: Mapping[int, list[object]]) -> Mapping[int, tuple]:
    return MappingProxyType({frame: tuple(items) for frame, items in sorted(groups.items())})
