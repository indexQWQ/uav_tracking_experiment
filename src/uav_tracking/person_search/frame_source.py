"""Open Phase 1A video files or numbered person-tracking image sequences."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np


VideoCaptureFactory = Callable[[str], Any]


def open_frame_source(
    source: Path,
    sequence_fps: float | None,
    video_capture_factory: VideoCaptureFactory = cv2.VideoCapture,
) -> Any:
    """Open a video file or a numbered JPG directory with a configured FPS."""

    if source.is_dir():
        if sequence_fps is None:
            raise ValueError("Image sequence source requires a configured source_fps")
        return ImageSequenceCapture(source, sequence_fps)
    return video_capture_factory(str(source))


class ImageSequenceCapture:
    """Expose a numbered JPG directory through the capture methods used by the experiment."""

    def __init__(self, directory: Path, fps: float) -> None:
        if not np.isfinite(fps) or fps <= 0:
            raise ValueError("Image sequence fps must be a finite number greater than zero")
        self._paths = _numbered_jpg_paths(directory)
        first = _read_frame(self._paths[0])
        self._height, self._width = first.shape[:2]
        self._fps = float(fps)
        self._position = 0
        self._opened = True
        self.source_frame_index = int(self._paths[0].stem) - 1

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> tuple[bool, np.ndarray | None]:
        if not self._opened or self._position >= len(self._paths):
            return False, None
        path = self._paths[self._position]
        frame = _read_frame(path)
        if frame.shape != (self._height, self._width, 3):
            raise RuntimeError(f"Image sequence frame has inconsistent dimensions: {path}")
        self.source_frame_index = int(path.stem)
        self._position += 1
        return True, frame

    def get(self, property_id: int) -> float:
        values = {
            cv2.CAP_PROP_FPS: self._fps,
            cv2.CAP_PROP_FRAME_WIDTH: self._width,
            cv2.CAP_PROP_FRAME_HEIGHT: self._height,
            cv2.CAP_PROP_FRAME_COUNT: len(self._paths),
            cv2.CAP_PROP_POS_FRAMES: self._position,
        }
        return float(values.get(property_id, 0.0))

    def release(self) -> None:
        self._opened = False


def _numbered_jpg_paths(directory: Path) -> list[Path]:
    paths = [path for path in directory.iterdir() if path.is_file() and path.suffix.lower() == ".jpg"]
    if not paths:
        raise ValueError(f"Image sequence directory contains no JPG frames: {directory}")
    if any(not path.stem.isdecimal() for path in paths):
        raise ValueError(f"Image sequence JPG filenames must have numeric stems: {directory}")
    paths.sort(key=lambda path: int(path.stem))
    numbers = [int(path.stem) for path in paths]
    expected = list(range(numbers[0], numbers[0] + len(numbers)))
    if numbers != expected:
        raise ValueError(f"Image sequence frame numbers must be continuous: {directory}")
    return paths


def _read_frame(path: Path) -> np.ndarray:
    frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError(f"Unable to read image sequence frame: {path}")
    return frame
