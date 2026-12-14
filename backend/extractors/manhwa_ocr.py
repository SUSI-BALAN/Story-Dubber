"""Manhwa image text extraction using EasyOCR.

Extracts dialogue bubbles from panel images, sorts them in reading order
(top-to-bottom by Y coordinate, left-to-right on ties) and returns a
structured list of dialogue blocks.
"""

from __future__ import annotations

from typing import List, Optional

import easyocr

_READER: Optional[easyocr.Reader] = None


def _get_reader() -> easyocr.Reader:
    """Lazily build a single shared EasyOCR reader (English by default)."""
    global _READER
    if _READER is None:
        _READER = easyocr.Reader(["en"], gpu=False)
    return _READER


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


def extract_text_from_images(image_paths: List[str]) -> List[dict]:
    """Extract and structure dialogue from a list of panel images.

    Args:
        image_paths: Ordered list of image file paths.

    Returns:
        A list of blocks ``[{"id", "image_path", "original_text", "speaker"}]``
        sorted top-to-bottom within each image.
    """
    reader = _get_reader()
    blocks: List[dict] = []
    block_id = 1

    for image_path in image_paths:
        raw_results = reader.readtext(image_path, detail=1, paragraph=False)
        if not raw_results:
            continue

        ordered = _sort_boxes_top_to_bottom(raw_results)
        for _bbox, text, _confidence in ordered:
            text = (text or "").strip()
            if not text:
                continue
            blocks.append(
                {
                    "id": block_id,
                    "image_path": image_path,
                    "original_text": text,
                    "speaker": "Male",
                }
            )
            block_id += 1

    return blocks
