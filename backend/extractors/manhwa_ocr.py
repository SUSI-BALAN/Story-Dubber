"""Manhwa image text extraction using EasyOCR.

Extracts dialogue bubbles from panel images, sorts them in reading order
(top-to-bottom by Y coordinate, left-to-right on ties) and returns a
structured list of dialogue blocks. Each block also carries the bubble's
normalized center (``center_x``/``center_y``) for camera focus in videos.

Wide panels are downscaled in memory to at most 900 px before OCR, and
single-character punctuation/SFX artifacts are discarded. Both Korean raw
manhwa and English scanlations are supported. EasyOCR is loaded once per
language set so repeated requests stay fast.
"""

from __future__ import annotations

import gc
import logging
import os
import re
import threading
from typing import Dict, List, Optional, Tuple

import easyocr
import numpy as np
from PIL import Image

from narration_quality import manhwa_ocr_correction

logger = logging.getLogger(__name__)

# Source-language presets. EasyOCR reads Korean and English together well, so
# Korean mode keeps both models loaded to catch sfx/English overlays.
LANGUAGE_MODELS: Dict[str, List[str]] = {
    "en": ["en"],
    "ko": ["ko", "en"],
    "auto": ["ko", "en"],
}
DEFAULT_SOURCE_LANGUAGE = "en"
OCR_MAX_WIDTH = 900
OCR_BATCH_SIZE = 8
# Process panels in small mini-batches so a 4 GB RTX 2050 never fills its VRAM
# on 200+ panel chapters, and never use CUDA with less than 2 GB free.
OCR_MINI_BATCH_SIZE = 15
OCR_MIN_FREE_VRAM_GB = 2.0
# EasyOCR confidence below this is usually decorative squiggles, screentone or
# halftone noise rather than readable dialogue.
OCR_MIN_CONFIDENCE = 0.30
# Reject strings where letters/digits are a minority (e.g. "~*~", "///").
OCR_MIN_ALNUM_RATIO = 0.45
# Boxes closer than these ratios are treated as parts of one speech bubble.
OCR_GROUP_VERTICAL_GAP_RATIO = 0.9
OCR_GROUP_HORIZONTAL_GAP_RATIO = 0.8

_READERS: Dict[Tuple[str, ...], easyocr.Reader] = {}
_NON_WORD_RE = re.compile(r"[\W_]+", re.UNICODE)

# --------------------------------------------------------------------------- #
# OCR cancellation + per-panel memory guards
# --------------------------------------------------------------------------- #
_ocr_cancel = threading.Event()
# Keep the requested Windows reserve free while processing panels.
OCR_RAM_STOP_GB = 4.0
# Warn (but continue) when available RAM falls this low.
OCR_RAM_WARN_GB = 1.5


def cancel_ocr() -> None:
    """Request cancellation of the in-flight OCR batch."""
    _ocr_cancel.set()


def reset_ocr_cancellation() -> None:
    """Clear the cancellation flag before starting a new OCR batch."""
    _ocr_cancel.clear()


def is_ocr_cancelled() -> bool:
    """Return True if cancellation has been requested."""
    return _ocr_cancel.is_set()


def _reader_on_cpu(source_language: Optional[str] = None) -> easyocr.Reader:
    """Force-build (or rebuild) an EasyOCR reader on the CPU.

    Used as a fallback when a CUDA reader runs out of VRAM mid-batch.
    """
    key = _normalize_language(source_language)
    languages = tuple(LANGUAGE_MODELS[key])
    _READERS.pop(languages, None)
    reader = easyocr.Reader(list(languages), gpu=False)
    _READERS[languages] = reader
    try:
        import model_manager

        model_manager.before_load("ocr", unload=_clear_readers, required_gb=0.0)
        model_manager.mark_active(reader, "cpu")
    except Exception:  # noqa: BLE001
        pass
    return reader


def _normalize_language(source_language: Optional[str]) -> str:
    key = str(source_language or DEFAULT_SOURCE_LANGUAGE).strip().lower()
    return key if key in LANGUAGE_MODELS else DEFAULT_SOURCE_LANGUAGE


def _clear_readers(_handle=None) -> None:
    """Release cached EasyOCR readers so their weights can be freed."""
    _READERS.clear()


def _flush_memory() -> None:
    """Collect Python garbage and release cached CUDA memory."""
    gc.collect()
    try:
        import model_manager

        model_manager.release_memory()
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 - torch may be unavailable
        pass


def _get_reader(source_language: Optional[str] = None) -> easyocr.Reader:
    """Lazily build a shared EasyOCR reader for the requested language set."""
    key = _normalize_language(source_language)
    languages = tuple(LANGUAGE_MODELS[key])
    reader = _READERS.get(languages)
    if reader is None:
        try:
            import model_manager

            device = model_manager.before_load(
                "ocr",
                unload=_clear_readers,
                required_gb=OCR_MIN_FREE_VRAM_GB,
            )
            use_gpu = device == "cuda" and model_manager.can_use_gpu(
                OCR_MIN_FREE_VRAM_GB
            )
        except Exception:  # noqa: BLE001 - never block OCR on the manager
            use_gpu = False
        reader = easyocr.Reader(list(languages), gpu=use_gpu)
        _READERS[languages] = reader
        try:
            import model_manager

            model_manager.mark_active(reader, "cuda" if use_gpu else "cpu")
        except Exception:  # noqa: BLE001
            pass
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


def _prepare_ocr_image(image_path: str):
    """Return ``(easyocr_input, ocr_w, ocr_h, source_w, source_h)``.

    EasyOCR works on numpy arrays. Wide webtoon strips are resized in memory
    to at most ``OCR_MAX_WIDTH`` pixels while preserving aspect ratio, which
    cuts CPU preprocessing without changing normalized bubble coordinates.
    ``source_w``/``source_h`` let callers map bounding boxes back to the
    original panel's pixel space.
    """
    try:
        with Image.open(image_path) as source:
            width, height = source.size
            if width <= OCR_MAX_WIDTH or height <= 0:
                return image_path, width, height, width, height

            target_height = max(1, round(height * OCR_MAX_WIDTH / width))
            resample = getattr(Image, "Resampling", Image).LANCZOS
            resized = source.convert("RGB").resize(
                (OCR_MAX_WIDTH, target_height), resample
            )
            rgb = np.asarray(resized)
            bgr = np.ascontiguousarray(rgb[:, :, ::-1])
            return bgr, OCR_MAX_WIDTH, target_height, width, height
    except (OSError, ValueError):
        size = _image_size(image_path)
        if size:
            return image_path, size[0], size[1], size[0], size[1]
        return image_path, 0, 0, 0, 0


def release_ocr_resources() -> None:
    """Unload the OCR model and free both GPU VRAM and system RAM."""
    try:
        import model_manager

        model_manager.unload_active("ocr")
    except Exception:  # noqa: BLE001 - cleanup must never raise
        pass
    _READERS.clear()
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 - torch may be unavailable
        pass


def _is_ocr_noise(text: str, confidence: Optional[float] = None) -> bool:
    """Reject low-confidence, punctuation-only and non-word OCR artifacts.

    Decorative handwriting and halftone squiggles usually come back with a low
    EasyOCR confidence and/or a text run where most characters are symbols, so
    both are filtered before a translation request is ever made.
    """
    if confidence is not None:
        try:
            if float(confidence) < OCR_MIN_CONFIDENCE:
                return True
        except (TypeError, ValueError):
            pass

    raw = str(text or "").strip()
    if re.match(r"(?i)^(?:https?://\S+\s*$|www\.\S+\s*$|scans?\s+by\s+\S|read\s+at\s+(?:https?://|www\.))", raw):
        return True
    # Discard short decorative SFX while retaining ordinary words and longer
    # scene-relevant effects such as "CRASH" or "BOOM".
    if len(raw) <= 5 and re.fullmatch(r"(?i)[!?~*#.,\-]+", raw):
        return True
    if not raw:
        return True
    cleaned_text = _NON_WORD_RE.sub("", raw)
    if len(cleaned_text) < 2:
        return True

    visible = [char for char in raw if not char.isspace()]
    if visible and (len(cleaned_text) / len(visible)) < OCR_MIN_ALNUM_RATIO:
        return True
    return False


def _same_text_line(a: List[int], b: List[int]) -> bool:
    """Return True when two boxes sit on the same line and are close together."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    height = min(max(1, ay2 - ay1), max(1, by2 - by1))
    vertical_overlap = min(ay2, by2) - max(ay1, by1)
    if vertical_overlap < 0.5 * height:
        return False
    horizontal_gap = max(0, max(ax1, bx1) - min(ax2, bx2))
    return horizontal_gap <= OCR_GROUP_HORIZONTAL_GAP_RATIO * height


def _same_text_column(a: List[int], b: List[int]) -> bool:
    """Return True when two boxes stack vertically inside the same bubble."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    width = min(max(1, ax2 - ax1), max(1, bx2 - bx1))
    height = min(max(1, ay2 - ay1), max(1, by2 - by1))
    horizontal_overlap = min(ax2, bx2) - max(ax1, bx1)
    if horizontal_overlap < 0.3 * width:
        return False
    vertical_gap = max(0, max(ay1, by1) - min(ay2, by2))
    return vertical_gap <= OCR_GROUP_VERTICAL_GAP_RATIO * height


def _group_boxes_by_bubble(boxes: List[dict]) -> List[List[dict]]:
    """Cluster nearby OCR boxes into whole-bubble groups.

    ``boxes`` is already in reading order (top-to-bottom, left-to-right), so a
    greedy pass that attaches a box to the nearest compatible group keeps the
    words of one speech bubble together. The translator then receives complete
    sentences instead of isolated word fragments.
    """
    groups: List[List[dict]] = []
    for box in boxes:
        bbox = box["bbox"]
        target = None
        for group in reversed(groups):
            if any(
                _same_text_line(bbox, member["bbox"])
                or _same_text_column(bbox, member["bbox"])
                for member in group
            ):
                target = group
                break
        if target is None:
            groups.append([box])
        else:
            target.append(box)
    return groups


def _union_bbox(boxes: List[dict]) -> List[int]:
    xs1 = [box["bbox"][0] for box in boxes]
    ys1 = [box["bbox"][1] for box in boxes]
    xs2 = [box["bbox"][2] for box in boxes]
    ys2 = [box["bbox"][3] for box in boxes]
    return [min(xs1), min(ys1), max(xs2), max(ys2)]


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
        ``[{"id", "image_path", "panel_index", "bbox", "original_text",
        "speaker", "center_x", "center_y"}]`` sorted top-to-bottom within
        each image. ``image_path`` is absolute, ``panel_index`` is the
        1-based panel position, ``bbox`` is ``[x1, y1, x2, y2]`` in original
        panel pixels and ``center_x``/``center_y`` are the normalized
        (0.0-1.0) bubble centers used for camera focus.
    """
    if is_ocr_cancelled():
        raise InterruptedError("OCR was cancelled")
    missing = []
    for index, path in enumerate(image_paths, start=1):
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                image.load()
        except (OSError, ValueError):
            missing.append(index)
    if missing:
        labels = ", ".join(f"panel_{index:04d}" for index in missing)
        raise ValueError(f"Missing or corrupt panels before OCR: {labels}. Retry extraction.")
    reader = _get_reader(source_language)
    blocks: List[dict] = []
    block_id = 1

    try:
        for panel_index, image_path in enumerate(image_paths, start=1):
            if is_ocr_cancelled():
                raise InterruptedError("OCR was cancelled")

            import resource_manager

            snap = resource_manager.get_resource_manager().snapshot()
            if snap.ram_available_gb < OCR_RAM_STOP_GB:
                logger.warning(
                    "OCR stopping at panel %d: available RAM %.1f GB < stop %.1f GB",
                    panel_index,
                    snap.ram_available_gb,
                    OCR_RAM_STOP_GB,
                )
                raise MemoryError(
                    f"OCR stopped before panel {panel_index}: only "
                    f"{snap.ram_available_gb:.1f} GB RAM is available"
                )
            if snap.ram_available_gb < OCR_RAM_WARN_GB:
                logger.warning(
                    "OCR low RAM %.1f GB available before panel %d",
                    snap.ram_available_gb,
                    panel_index,
                )

            (
                ocr_image,
                ocr_width,
                ocr_height,
                source_width,
                source_height,
            ) = _prepare_ocr_image(image_path)
            try:
                raw_results = reader.readtext(
                    ocr_image,
                    detail=1,
                    paragraph=False,
                    batch_size=OCR_BATCH_SIZE,
                )
            except Exception as exc:  # noqa: BLE001 - fall back to CPU on OOM
                msg = str(exc).lower()
                if "cuda" in msg or "out of memory" in msg:
                    logger.warning(
                        "OCR CUDA error on panel %d, retrying on CPU: %s",
                        panel_index,
                        exc,
                    )
                    reader = _reader_on_cpu(source_language)
                    raw_results = reader.readtext(
                        ocr_image,
                        detail=1,
                        paragraph=False,
                        batch_size=OCR_BATCH_SIZE,
                    )
                else:
                    raise
            absolute_path = os.path.abspath(image_path)
            panel_block_count = 0

            if raw_results:
                if ocr_width <= 0 or ocr_height <= 0:
                    ocr_width = int(max((p[0] for r in raw_results for p in r[0]), default=1))
                    ocr_height = int(max((p[1] for r in raw_results for p in r[0]), default=1))
                if source_width <= 0 or source_height <= 0:
                    source_width, source_height = ocr_width, ocr_height

                scale_x = source_width / max(ocr_width, 1)
                scale_y = source_height / max(ocr_height, 1)

                ordered = _sort_boxes_top_to_bottom(raw_results)
                panel_boxes: List[dict] = []
                for bbox, text, confidence in ordered:
                    text = (text or "").strip()
                    if _is_ocr_noise(text, confidence):
                        continue
                    xs = [float(point[0]) * scale_x for point in bbox]
                    ys = [float(point[1]) * scale_y for point in bbox]
                    pixel_bbox = [
                        int(round(min(xs))),
                        int(round(min(ys))),
                        int(round(max(xs))),
                        int(round(max(ys))),
                    ]
                    panel_boxes.append(
                        {
                            "bbox": pixel_bbox,
                            "text": text,
                            "confidence": float(confidence or 0.0),
                        }
                    )

                for group in _group_boxes_by_bubble(panel_boxes):
                    group.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
                    text = " ".join(
                        " ".join(item["text"].split()) for item in group
                    ).strip()
                    if not text:
                        continue
                    pixel_bbox = _union_bbox(group)
                    kind = ("sound_effect" if text.upper().strip("!?. ") in {"BOOM", "BANG", "CRASH", "THUD", "WHOOSH"}
                            else "thought" if text.startswith("(") and text.endswith(")")
                            else "dialogue")
                    _, ocr_review = manhwa_ocr_correction(text)
                    if re.match(r"^(?:©|copyright\b|all rights reserved\b|(?:translated|typeset|cleaned|edited|lettered|scanned) by\b|(?:https?://|www\.))", text, re.I):
                        kind = "possible_credit"
                        ocr_review.append("Possible credit or watermark. Compare with the panel before adding narration.")
                    if text.endswith(("-", "…", "...")) or pixel_bbox[0] <= 2 or pixel_bbox[2] >= source_width - 2:
                        ocr_review.append("Possible clipped or incomplete OCR dialogue; compare the panel")
                    center_x = (
                        (pixel_bbox[0] + pixel_bbox[2]) / 2.0
                    ) / max(source_width, 1)
                    center_y = (
                        (pixel_bbox[1] + pixel_bbox[3]) / 2.0
                    ) / max(source_height, 1)
                    blocks.append(
                        {
                            "id": block_id,
                            "image_path": absolute_path,
                            "panel_index": panel_index,
                            "bbox": pixel_bbox,
                            "original_text": text,
                            "source_kind": kind,
                            "ocr_review": ocr_review,
                            "speaker": "Male",
                            "center_x": round(min(max(center_x, 0.0), 1.0), 4),
                            "center_y": round(min(max(center_y, 0.0), 1.0), 4),
                        }
                    )
                    block_id += 1
                    panel_block_count += 1

            if panel_block_count == 0:
                # Keep every panel in the video sequence. Panels with only art
                # get a silent 1.8s visual beat in video_maker.py.
                blocks.append(
                    {
                        "id": block_id,
                        "image_path": absolute_path,
                        "panel_index": panel_index,
                        "bbox": None,
                        "original_text": "",
                        "tamil_text": "",
                        "speaker": "Narrator",
                        "silent": True,
                        "center_x": 0.5,
                        "center_y": 0.5,
                    }
                )
                block_id += 1

            if panel_index % OCR_MINI_BATCH_SIZE == 0:
                _flush_memory()
    finally:
        release_ocr_resources()

    return blocks
