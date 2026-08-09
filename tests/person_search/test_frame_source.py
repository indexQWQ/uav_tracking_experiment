"""Tests for video and numbered-JPG Phase 1A frame sources."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from uav_tracking.person_search.frame_source import ImageSequenceCapture, open_frame_source


class ImageSequenceCaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)

    def test_reads_numbered_frames_in_numeric_order_and_preserves_frame_number(self) -> None:
        for number, value in ((1, 10), (2, 20), (3, 30)):
            frame = np.full((12, 16, 3), value, dtype=np.uint8)
            self.assertTrue(cv2.imwrite(str(self.root / f"{number:07d}.jpg"), frame))

        capture = ImageSequenceCapture(self.root, fps=25.0)
        values = []
        source_indices = []
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            values.append(int(np.median(frame)))
            source_indices.append(capture.source_frame_index)

        self.assertEqual([10, 20, 30], values)
        self.assertEqual([1, 2, 3], source_indices)
        self.assertEqual(25.0, capture.get(cv2.CAP_PROP_FPS))
        self.assertEqual(16.0, capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.assertEqual(12.0, capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.assertEqual(3.0, capture.get(cv2.CAP_PROP_FRAME_COUNT))
        capture.release()
        self.assertFalse(capture.isOpened())

    def test_rejects_empty_non_numeric_and_non_continuous_sequences(self) -> None:
        with self.assertRaisesRegex(ValueError, "no JPG"):
            ImageSequenceCapture(self.root, fps=30.0)

        cv2.imwrite(str(self.root / "frame.jpg"), np.zeros((4, 4, 3), dtype=np.uint8))
        with self.assertRaisesRegex(ValueError, "numeric"):
            ImageSequenceCapture(self.root, fps=30.0)

        (self.root / "frame.jpg").unlink()
        for name in ("0000001.jpg", "0000003.jpg"):
            cv2.imwrite(str(self.root / name), np.zeros((4, 4, 3), dtype=np.uint8))
        with self.assertRaisesRegex(ValueError, "continuous"):
            ImageSequenceCapture(self.root, fps=30.0)

    def test_keeps_video_capture_factory_for_file_sources(self) -> None:
        source = self.root / "input.mp4"
        source.write_bytes(b"video")
        sentinel = object()
        calls = []

        opened = open_frame_source(source, None, lambda path: calls.append(path) or sentinel)

        self.assertIs(sentinel, opened)
        self.assertEqual([str(source)], calls)


if __name__ == "__main__":
    unittest.main()
