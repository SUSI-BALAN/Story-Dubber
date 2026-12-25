"""Deterministic OCR pipeline checks that do not load EasyOCR weights."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from extractors import manhwa_ocr  # noqa: E402


class _Reader:
    def readtext(self, *_args, **_kwargs):
        # Deliberately provide bottom text first; production must sort by Y.
        return [
            ([(10, 60), (50, 60), (50, 75), (10, 75)], "BOTTOM LINE", 0.99),
            ([(12, 10), (52, 10), (52, 25), (12, 25)], "TOP LINE", 0.99),
        ]


class OCRPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.panel = str(Path(self._temporary.name) / "panel.png")
        Image.new("RGB", (100, 100), "white").save(self.panel)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def test_single_panel_uses_resource_manager_singleton_and_orders_text(self) -> None:
        manager = SimpleNamespace(snapshot=lambda: SimpleNamespace(ram_available_gb=8.0))
        manhwa_ocr.reset_ocr_cancellation()
        with (
            patch.object(manhwa_ocr, "_get_reader", return_value=_Reader()),
            patch.object(manhwa_ocr, "_prepare_ocr_image", return_value=("pixels", 100, 100, 100, 100)),
            patch.object(manhwa_ocr, "release_ocr_resources"),
            patch("resource_manager.get_resource_manager", return_value=manager),
        ):
            blocks = manhwa_ocr.extract_text_from_images([self.panel], "en")

        self.assertEqual([block["original_text"] for block in blocks], ["TOP LINE", "BOTTOM LINE"])
        self.assertEqual([block["panel_index"] for block in blocks], [1, 1])
        self.assertTrue(all(block["image_path"].endswith("panel.png") for block in blocks))

    def test_cancel_is_reported_instead_of_returning_partial_blocks(self) -> None:
        manhwa_ocr.cancel_ocr()
        with (
            patch.object(manhwa_ocr, "_get_reader", return_value=_Reader()),
            patch.object(manhwa_ocr, "release_ocr_resources"),
        ):
            with self.assertRaisesRegex(InterruptedError, "cancelled"):
                manhwa_ocr.extract_text_from_images([self.panel], "en")
        manhwa_ocr.reset_ocr_cancellation()

    def test_ram_reserve_stops_instead_of_silently_skipping_panels(self) -> None:
        manager = SimpleNamespace(snapshot=lambda: SimpleNamespace(ram_available_gb=3.9))
        manhwa_ocr.reset_ocr_cancellation()
        with (
            patch.object(manhwa_ocr, "_get_reader", return_value=_Reader()),
            patch.object(manhwa_ocr, "release_ocr_resources"),
            patch("resource_manager.get_resource_manager", return_value=manager),
        ):
            with self.assertRaisesRegex(MemoryError, "OCR stopped"):
                manhwa_ocr.extract_text_from_images([self.panel], "en")


if __name__ == "__main__":
    unittest.main()
