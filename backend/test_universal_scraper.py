"""Live smoke test for representative manhwa reader engines.

Run from the repository root with:
    backend/.venv/Scripts/python.exe backend/test_universal_scraper.py

The test uses public sample chapter pages linked through EverythingMoe's
manhwa source list. It downloads only the first five panels per reader so the
OCR smoke test stays bounded.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from importlib.util import find_spec

from PIL import Image, UnidentifiedImageError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("EASYOCR_MODULE_PATH", str(ROOT / "backend" / ".easyocr"))
os.environ.setdefault(
    "PLAYWRIGHT_BROWSERS_PATH",
    str(ROOT / "backend" / ".venv" / "ms-playwright"),
)

from backend.extractors import manhwa_ocr, manhwa_scraper


DIRECTORY_URL = "https://everythingmoe.com/section/manhwa"
CHAPTER_CASES = (
    (
        "Webtoons",
        "https://www.webtoons.com/en/action/omniscient-reader/"
        "episode-0-prologue/viewer?title_no=2154&episode_no=1",
    ),
    ("Tapas", "https://tapas.io/episode/2803003"),
    # MangaGG is linked from EverythingMoe's manhwa source list and uses a
    # WordPress/Madara-style chapter reader.
    (
        "MangaGG (Madara-style reader)",
        "https://mangagg.com/comic/from-earth-s-weakest-to-the-universe-s-strongest/chapter-1/",
    ),
)
MAX_TEST_PANELS = 5
MIN_PANEL_WIDTH = 350
MIN_PANEL_HEIGHT = 300
MAX_PANEL_ASPECT_RATIO = 3.5


def _check_directory_url_rejection() -> None:
    try:
        manhwa_scraper.scrape_and_extract(DIRECTORY_URL)
    except ValueError as exc:
        message = str(exc).lower()
        assert "chapter/episode" in message and "directory" in message, (
            f"Directory rejection was not helpful: {exc}"
        )
        print(f"PASS directory URL rejected clearly: {exc}")
        return
    raise AssertionError("EverythingMoe directory URL was not rejected")


def _check_chromium_launch() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            print(f"PASS Chromium launches through Playwright ({browser.version})")
        finally:
            browser.close()


def _image_dimensions(image_path: str) -> tuple[int, int]:
    try:
        with Image.open(image_path) as image:
            size = image.size
            image.verify()
            return size
    except (OSError, UnidentifiedImageError) as exc:
        raise AssertionError(f"Downloaded panel is not a readable image: {image_path}") from exc


def _install_ocr_input_checks():
    """Validate saved panels immediately before they enter the real OCR code."""
    original = manhwa_scraper.extract_text_from_images
    captured: list[str] = []

    def checked_extract(image_paths, source_language=None):
        assert image_paths, "Scraper called OCR with no downloaded panels"
        for image_path in image_paths:
            width, height = _image_dimensions(image_path)
            assert width >= MIN_PANEL_WIDTH and height >= MIN_PANEL_HEIGHT, (
                f"Tiny icon/ad image reached OCR: {image_path} ({width}x{height})"
            )
            assert width / height <= MAX_PANEL_ASPECT_RATIO, (
                f"Wide banner image reached OCR: {image_path} ({width}x{height})"
            )
        captured.extend(image_paths)
        return manhwa_ocr.extract_text_from_images(image_paths, source_language)

    manhwa_scraper.extract_text_from_images = checked_extract
    return original, captured


def main() -> int:
    if find_spec("playwright") is None:
        raise RuntimeError("Playwright is not installed in backend/.venv")
    print("PASS Playwright package is installed")
    _check_chromium_launch()
    _check_directory_url_rejection()

    original_ocr, captured_paths = _install_ocr_input_checks()
    try:
        for label, chapter_url in CHAPTER_CASES:
            before_ocr_count = len(captured_paths)
            blocks = manhwa_scraper.scrape_and_extract(
                chapter_url,
                source_language="en",
                max_panels=MAX_TEST_PANELS,
            )
            paths_for_case = captured_paths[before_ocr_count:]
            assert paths_for_case, f"{label}: no valid panel images reached OCR"
            assert blocks, f"{label}: OCR returned no text blocks"
            assert all(block.get("original_text", "").strip() for block in blocks), (
                f"{label}: OCR returned an empty text block"
            )
            assert all(block.get("image_path") for block in blocks), (
                f"{label}: OCR blocks did not retain their source panel paths"
            )
            print(
                f"PASS {label}: {len(paths_for_case)} valid panel image(s) passed to OCR; "
                f"{len(blocks)} text block(s) extracted"
            )
    finally:
        manhwa_scraper.extract_text_from_images = original_ocr

    print("\nALL UNIVERSAL SCRAPER CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # concise CLI failure
        print(f"UNIVERSAL SCRAPER FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
