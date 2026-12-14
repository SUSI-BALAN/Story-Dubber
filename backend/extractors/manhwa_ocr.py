"""Manhwa image text extraction using EasyOCR.

Extracts dialogue bubbles from panel images, sorts them in reading order
(top-to-bottom by Y coordinate, left-to-right on ties) and returns a
structured list of dialogue blocks. Each block also carries the bubble's
normalized center (``center_x``/``center_y``) for camera focus in videos.

Both Korean raw manhwa and English scanlations are supported. EasyOCR is
loaded once per language set so repeated requests stay fast.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import easyocr
from PIL import Image

# Source-language presets. EasyOCR reads Korean and English together well, so
# Korean mode keeps both models loaded to catch sfx/English overlays.
LANGUAGE_MODELS: Dict[str, List[str]] = {
    "en": ["en"],
    "ko": ["ko", "en"],
    "auto": ["ko", "en"],
}
DEFAULT_SOURCE_LANGUAGE = "en"

_READERS: Dict[Tuple[str, ...], easyocr.Reader] = {}


def _normalize_language(source_language: Optional[str]) -> str:
    key = str(source_language or DEFAULT_SOURCE_LANGUAGE).strip().lower()
    return key if key in LANGUAGE_MODELS else DEFAULT_SOURCE_LANGUAGE


def _get_reader(source_language: Optional[str] = None) -> easyocr.Reader:
    """Lazily build a shared EasyOCR reader for the requested language set."""
    key = _normalize_language(source_language)
    languages = tuple(LANGUAGE_MODELS[key])
    reader = _READERS.get(languages)
    if reader is None:
        reader = easyocr.Reader(list(languages), gpu=False)
        _READERS[languages] = reader
    return reader


def _sort_boxes_top_to_bottom(results: list) -> list:
    """Sort EasyOCR results in reading order.

    Each EasyOCR result is ``(bbox, text, confidence)`` where ``bbox`` is a
    list of four ``(x, y)`` corner points. We sort by the top Y coordinate of
    the bubble, then by X to break ties.
    """

    def key(result):
        bbox = result[0]
        ys = [point[1] for point in bbox]
        xs = [point[0] for point in bbox]
        return (min(ys), min(xs))

    return sorted(results, key=key)


def _normalized_center(
    bbox: list,
    width: int,
    height: int,
) -> Tuple[float, float]:
    """Return the bubble's center as normalized ``(x, y)`` in ``0.0..1.0``."""
    xs = [float(point[0]) for point in bbox]
    ys = [float(point[1]) for point in bbox]
    center_x = ((min(xs) + max(xs)) / 2.0) / max(width, 1)
    center_y = ((min(ys) + max(ys)) / 2.0) / max(height, 1)
    return (
        min(max(center_x, 0.0), 1.0),
        min(max(center_y, 0.0), 1.0),
    )


def _image_size(path: str) -> Optional[Tuple[int, int]]:
    try:
        with Image.open(path) as image:
            return image.size
    except (OSError, ValueError):
        return None


def extract_text_from_images(
    image_paths: List[str],
    source_language: Optional[str] = None,
) -> List[dict]:
    """Extract and structure dialogue from a list of panel images.

    Args:
        image_paths: Ordered list of image file paths.
        source_language: ``"en"`` (default), ``"ko"`` or ``"auto"``. Korean
            mode loads ``["ko", "en"]`` so raw manhwa and English overlays both
            extract accurately.

    Returns:
        A list of blocks
        ``[{"id", "image_path", "original_text", "speaker", "center_x", "center_y"}]``
        sorted top-to-bottom within each image. ``center_x``/``center_y`` are
        the normalized (0.0-1.0) bubble centers used for camera focus.
    """
    reader = _get_reader(source_language)
    blocks: List[dict] = []
    block_id = 1

    for image_path in image_paths:
        raw_results = reader.readtext(image_path, detail=1, paragraph=False)
        if not raw_results:
            continue

        image_width, image_height = _image_size(image_path) or (0, 0)
        if image_width <= 0 or image_height <= 0:
            image_width = int(max((p[0] for r in raw_results for p in r[0]), default=1))
            image_height = int(max((p[1] for r in raw_results for p in r[0]), default=1))

        ordered = _sort_boxes_top_to_bottom(raw_results)
        for bbox, text, _confidence in ordered:
            text = (text or "").strip()
            if not text:
                continue
            center_x, center_y = _normalized_center(bbox, image_width, image_height)
            blocks.append(
                {
                    "id": block_id,
                    "image_path": image_path,
                    "original_text": text,
                    "speaker": "Male",
                    "center_x": round(center_x, 4),
                    "center_y": round(center_y, 4),
                }
            )
            block_id += 1

    return blocks
