"""CPU-only smart panel boundary slicer for Manhwa / Manga images.

Inspired by koma-studio, this module detects whitespace gutters in tall
continuous Webtoon strips or multi-panel Manga pages and slices them into
clean individual ``panel_0001.png``, ``panel_0002.png``... images.

Design goals:
* Lightweight CPU OpenCV / NumPy / Pillow only — zero GPU VRAM.
* Gutter cuts only happen on fully uniform background rows/columns that are
  thick enough to be real gutters, so speech bubbles are never sliced in half.
* Minimum panel height/width guards merge any candidate region that would be
  too small to contain a readable panel.
"""

from __future__ import annotations

import gc
import os
import tempfile
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

try:
    import cv2  # noqa: F401 - optional acceleration / colour conversion
except Exception:  # pragma: no cover - cv2 is installed in the project venv
    cv2 = None

MIN_PANEL_HEIGHT = 300


def _save_png_atomic(panel: Image.Image, target: str) -> bool:
    fd, temporary = tempfile.mkstemp(prefix="split_write_", suffix=".png", dir=os.path.dirname(target))
    os.close(fd)
    try:
        panel.save(temporary, format="PNG")
        with Image.open(temporary) as check:
            check.verify()
        os.replace(temporary, target)
        return True
    except (OSError, ValueError):
        return False
    finally:
        try:
            os.remove(temporary)
        except OSError:
            pass
MIN_PANEL_WIDTH = 160
MIN_GUTTER_PX = 8
MAX_GUTTER_PX = 60
GUTTER_RATIO = 0.008
BACKGROUND_TOLERANCE = 18
UNIFORM_STD_MAX = 7.0
BLANK_PIXEL_FRACTION = 0.97


def _to_gray(array: np.ndarray) -> np.ndarray:
    if array.ndim == 2:
        return array.astype(np.float32)
    if array.shape[2] >= 4:
        array = array[:, :, :3]
    if cv2 is not None:
        try:
            return cv2.cvtColor(array, cv2.COLOR_RGB2GRAY).astype(np.float32)
        except Exception:  # noqa: BLE001
            pass
    return (
        array[:, :, 0] * 0.299
        + array[:, :, 1] * 0.587
        + array[:, :, 2] * 0.114
    ).astype(np.float32)


def _background_level(gray: np.ndarray) -> float:
    """Estimate gutter background brightness from the outer image border."""
    rows = max(1, min(3, gray.shape[0]))
    cols = max(1, min(3, gray.shape[1]))
    border = np.concatenate(
        [
            gray[:rows, :].ravel(),
            gray[-rows:, :].ravel(),
            gray[:, :cols].ravel(),
            gray[:, -cols:].ravel(),
        ]
    )
    if border.size == 0:
        return 255.0
    return float(np.median(border))


def _axis_gutter_mask(gray: np.ndarray, horizontal: bool) -> np.ndarray:
    """Return a boolean mask of rows (horizontal) or columns that are gutters."""
    data = gray if horizontal else gray.T
    if data.size == 0:
        return np.zeros(data.shape[0], dtype=bool)
    bg = _background_level(gray)
    std = data.std(axis=1)
    diff = np.abs(data - bg)
    blank_fraction = (diff <= BACKGROUND_TOLERANCE).mean(axis=1)
    return (std <= UNIFORM_STD_MAX) & (blank_fraction >= BLANK_PIXEL_FRACTION)


def safe_gutter_crop(image: Image.Image, protected_boxes=()) -> Optional[Tuple[int, int, int, int]]:
    """Trim only uniform outer gutters while retaining every protected OCR box."""
    width, height = image.size
    if width < MIN_PANEL_WIDTH or height < MIN_PANEL_HEIGHT:
        return None
    sample = image.convert("RGB")
    sample.thumbnail((900, 1200))
    gray = _to_gray(np.asarray(sample))
    masks = (_axis_gutter_mask(gray, False), _axis_gutter_mask(gray, True))
    edges = []
    for mask, original in zip(masks, (width, height)):
        lead = next((i for i, value in enumerate(mask) if not value), len(mask))
        tail = next((i for i, value in enumerate(mask[::-1]) if not value), len(mask))
        if lead == len(mask) or lead + tail >= len(mask):
            return None
        margin = max(8, round(original * 0.015))
        edges.append((max(0, round(lead * original / len(mask)) - margin),
                      min(original, original - round(tail * original / len(mask)) + margin)))
    left, right = edges[0]
    top, bottom = edges[1]
    if (right - left < MIN_PANEL_WIDTH or bottom - top < MIN_PANEL_HEIGHT
            or (width * height - (right - left) * (bottom - top)) / (width * height) < 0.06):
        return None
    for box in protected_boxes:
        if len(box) != 4 or box[0] < left or box[1] < top or box[2] > right or box[3] > bottom:
            return None
    return left, top, right, bottom


def _gutter_cuts(mask: np.ndarray, total: int, min_gutter: int, min_segment: int) -> List[int]:
    """Convert a gutter mask into cut positions respecting segment guards."""
    runs: List[Tuple[int, int]] = []
    start: Optional[int] = None
    for index, is_gutter in enumerate(mask):
        if is_gutter and start is None:
            start = index
        elif not is_gutter and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(mask)))

    cuts: List[int] = []
    last_cut = 0
    for run_start, run_end in runs:
        length = run_end - run_start
        if length < min_gutter:
            continue
        cut = (run_start + run_end) // 2
        if cut - last_cut < min_segment or total - cut < min_segment:
            continue
        cuts.append(cut)
        last_cut = cut
    return cuts


def _min_gutter(dimension: int) -> int:
    return max(MIN_GUTTER_PX, min(MAX_GUTTER_PX, int(dimension * GUTTER_RATIO)))


def _cut_segments(cuts: Sequence[int], total: int) -> List[Tuple[int, int]]:
    bounds = [0, *cuts, total]
    return [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]


def _split_vertical(
    region: np.ndarray,
    min_panel_height: int,
    min_panel_width: int,
) -> List[np.ndarray]:
    height, width = region.shape[:2]
    if width < min_panel_width * 2:
        return [region]
    gray = _to_gray(region)
    mask = _axis_gutter_mask(gray, horizontal=False)
    if mask.all() or not mask.any():
        return [region]
    cuts = _gutter_cuts(
        mask,
        width,
        _min_gutter(width),
        max(min_panel_width, int(width * 0.18)),
    )
    if not cuts:
        return [region]
    return [
        region[:, x0:x1]
        for x0, x1 in _cut_segments(cuts, width)
    ]


def _split_region(
    region: np.ndarray,
    min_panel_height: int,
    min_panel_width: int,
) -> List[np.ndarray]:
    height, width = region.shape[:2]
    if height < min_panel_height * 2:
        return _split_vertical(region, min_panel_height, min_panel_width)

    gray = _to_gray(region)
    mask = _axis_gutter_mask(gray, horizontal=True)
    if mask.all() or not mask.any():
        return _split_vertical(region, min_panel_height, min_panel_width)
    cuts = _gutter_cuts(mask, height, _min_gutter(height), min_panel_height)
    if not cuts:
        return _split_vertical(region, min_panel_height, min_panel_width)

    segments: List[np.ndarray] = []
    for y0, y1 in _cut_segments(cuts, height):
        band = region[y0:y1, :]
        segments.extend(_split_vertical(band, min_panel_height, min_panel_width))
    return segments


def split_pil_image(
    image: Image.Image,
    min_panel_height: int = MIN_PANEL_HEIGHT,
    min_panel_width: int = MIN_PANEL_WIDTH,
) -> List[Image.Image]:
    """Slice a PIL image into panel images using whitespace gutter detection.

    Returns a list with the original image when no clean split is possible.
    """
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    array = np.asarray(image)
    regions = _split_region(array, int(min_panel_height), int(min_panel_width))
    if len(regions) < 2:
        return [image.copy()]
    panels: List[Image.Image] = []
    for region in regions:
        if region.size == 0:
            continue
        panels.append(Image.fromarray(np.ascontiguousarray(region)))
    return panels or [image.copy()]


def slice_image(
    image_path: str,
    output_dir: str,
    start_index: int = 1,
    min_panel_height: int = MIN_PANEL_HEIGHT,
    min_panel_width: int = MIN_PANEL_WIDTH,
) -> List[str]:
    """Slice ``image_path`` into ``output_dir/panel_XXXX.png`` files.

    Always writes at least one file so callers can simply consume the returned
    list. Returns absolute paths in reading order.
    """
    os.makedirs(output_dir, exist_ok=True)
    try:
        with Image.open(image_path) as source:
            source.load()
            panels = split_pil_image(
                source,
                min_panel_height=min_panel_height,
                min_panel_width=min_panel_width,
            )
    except (OSError, ValueError):
        return []

    paths: List[str] = []
    for offset, panel in enumerate(panels):
        target = os.path.join(output_dir, f"panel_{start_index + offset:04d}.png")
        try:
            if not _save_png_atomic(panel, target):
                continue
        except (OSError, ValueError):
            continue
        paths.append(os.path.abspath(target))
    return paths


def slice_images(
    image_paths: Sequence[str],
    output_dir: str,
    min_panel_height: int = MIN_PANEL_HEIGHT,
    min_panel_width: int = MIN_PANEL_WIDTH,
) -> List[str]:
    """Slice a sequence of images sequentially into numbered panel PNGs."""
    os.makedirs(output_dir, exist_ok=True)
    paths: List[str] = []
    index = 1
    for image_path in image_paths:
        written = slice_image(
            image_path,
            output_dir,
            start_index=index,
            min_panel_height=min_panel_height,
            min_panel_width=min_panel_width,
        )
        if written:
            paths.extend(written)
            index += len(written)
    gc.collect()
    return paths


def needs_slicing(image_path: str, min_panel_height: int = MIN_PANEL_HEIGHT) -> bool:
    """Return True when an image is tall enough to be a continuous strip."""
    try:
        with Image.open(image_path) as image:
            width, height = image.size
    except (OSError, ValueError):
        return False
    return height >= max(min_panel_height * 2, int(width * 1.5))


def split_image_in_place(
    image_path: str,
    output_dir: Optional[str] = None,
    min_panel_height: int = MIN_PANEL_HEIGHT,
    min_panel_width: int = MIN_PANEL_WIDTH,
) -> List[str]:
    """Split a tall strip into temporary PNGs, removing the source if split.

    Returns the list of panel image paths (the original path when no split
    happened). Split outputs use a ``split_tmp_`` prefix so callers can
    renumber them into the canonical ``panel_XXXX.png`` sequence.
    """
    source = os.path.abspath(image_path)
    if not needs_slicing(source, min_panel_height):
        return [source]
    directory = output_dir or os.path.dirname(source)
    os.makedirs(directory, exist_ok=True)
    try:
        with Image.open(source) as image:
            image.load()
            panels = split_pil_image(
                image,
                min_panel_height=min_panel_height,
                min_panel_width=min_panel_width,
            )
    except (OSError, ValueError):
        return [source]
    if len(panels) < 2:
        return [source]

    stem = os.path.splitext(os.path.basename(source))[0]
    written: List[str] = []
    for offset, panel in enumerate(panels, start=1):
        target = os.path.join(directory, f"split_tmp_{stem}_{offset:04d}.png")
        try:
            if not _save_png_atomic(panel, target):
                continue
        except (OSError, ValueError):
            continue
        written.append(os.path.abspath(target))
    if len(written) != len(panels):
        for path in written:
            try:
                os.remove(path)
            except OSError:
                pass
        return [source]
    try:
        os.remove(source)
    except OSError:
        pass
    gc.collect()
    return written
