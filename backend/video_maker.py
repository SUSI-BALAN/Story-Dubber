"""Low-RAM panel-by-panel FFmpeg video rendering.

Each dialogue line is rendered as its own short ``.mp4`` segment by a direct
FFmpeg invocation (``zoompan`` centred gently on the block's bubble focus,
burned-in Tamil ``drawtext`` subtitles), so only one panel image and one audio
clip are ever in memory at a time.  The segments are then merged with a
zero-reencode ``-f concat -c copy`` pass (optionally mixing low-volume BGM
into the audio stream in that same pass), and the temporary ``segments/``
folder is deleted.  Merged ``.mp3`` audiobook plus ``.srt`` / ``.vtt`` tracks
are produced exactly as before.
"""

from __future__ import annotations

import glob
import gc
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import functools
import inspect
from file_lock import locked
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from extractors.panel_splitter import safe_gutter_crop

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BACKEND_ROOT = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "output")
BGM_DIR = os.path.join(_BACKEND_ROOT, "assets", "bgm")

ASPECT_SIZES = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
}

# Low-resolution draft renders (roughly 2x fewer pixels than full size).
DRAFT_SIZES = {
    "9:16": (720, 1280),
    "16:9": (1280, 720),
    "1:1": (720, 720),
}

# Subtitle size is a fraction of the video width so it scales with the frame.
FONT_SIZE_SCALE = {
    "small": 0.040,
    "medium": 0.052,
    "large": 0.066,
}

SUBTITLE_COLORS = {
    "white": (255, 255, 255),
    "yellow": (255, 224, 102),
    "cyan": (102, 224, 255),
}

BGM_MOODS = ("calm", "action", "suspense")
ZOOM_PRESETS = ("bubble", "center", "wide", "pan_down")
EDITOR_MODES = ("auto", "manual")
STYLE_PRESETS = ("default", "tamil_recap", "shorts_vertical")
# Legacy/fallback placeholder that must never be spoken or drawn as a subtitle.
_PLACEHOLDER_TRANSLATIONS = {"மொழிபெயர்ப்பு கிடைக்கவில்லை"}

# Style preset behaviour: aspect override, backdrop blur, caption placement,
# narration tempo (atempo) and default silent-panel beat length.
_PRESET_ASPECT = {"tamil_recap": "16:9", "shorts_vertical": "9:16"}
_PRESET_BACKDROP = {"tamil_recap": True}
_PRESET_CAPTION_POSITION = {
    "tamil_recap": "lower_third",
    "shorts_vertical": "center",
}
_PRESET_TEMPO = {
    "tamil_recap": 1.08,
    "shorts_vertical": 1.15,
}
_PRESET_SILENT_SECONDS = {
    "tamil_recap": 1.0,
    "shorts_vertical": 0.7,
}
_PRESET_DEFAULT_FONT_COLOR = {
    "tamil_recap": "yellow",
    "shorts_vertical": "white",
}
_PANEL_FILE_RE = re.compile(r"^panel_(\d+)\.(?:png|jpe?g|webp|bmp|gif)$", re.I)
BGM_SAMPLE_RATE = 44100
BGM_SECONDS = 8.0
SILENT_PANEL_SECONDS = 1.8
SILENT_WAV_SAMPLE_RATE = 44100

# The bundled font must win so rendering is deterministic across machines.
_BUNDLED_TAMIL_FONT = os.path.join(
    _BACKEND_ROOT, "assets", "fonts", "NotoSansTamil-Regular.ttf"
)

_FONT_CANDIDATES = [
    _BUNDLED_TAMIL_FONT,
    r"C:\Windows\Fonts\Nirmala.ttc",          # Nirmala UI (Windows 8+)
    r"C:\Windows\Fonts\Nirmala.ttf",
    r"C:\Windows\Fonts\latha.ttf",            # Latha (Windows)
    r"C:\Windows\Fonts\vijaya.ttf",           # Vijaya (Windows)
    r"C:\Windows\Fonts\NotoSansTamil-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansTamilUI-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansTamil-Regular.otf",
    "/usr/share/fonts/truetype/lohit-tamil/Lohit-Tamil.ttf",
    "/Library/Fonts/NotoSansTamil-Regular.ttf",
]


def _find_tamil_font() -> str:
    """Return a Tamil-capable Unicode font path or raise a clear error.

    A bundled font is preferred so behaviour is identical on every machine.
    Falling back to Pillow's bitmap default is refused because it renders
    Tamil script as empty boxes.
    """
    if os.path.exists(_BUNDLED_TAMIL_FONT):
        return _BUNDLED_TAMIL_FONT

    for candidate in _FONT_CANDIDATES:
        if os.path.exists(candidate):
            return candidate

    patterns = [
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "*Tamil*.ttf"),
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "*Tamil*.ttc"),
        "/usr/share/fonts/**/*Tamil*.ttf",
        "/usr/share/fonts/**/*Tamil*.otf",
        "/Library/Fonts/*Tamil*.ttf",
    ]
    for pattern in patterns:
        matches = glob.glob(pattern, recursive=True)
        if matches:
            return matches[0]

    raise RuntimeError("No Tamil-capable font found")


def _load_font(font_path: Optional[str], size: int) -> ImageFont.FreeTypeFont:
    if not font_path:
        raise RuntimeError("No Tamil-capable font found")
    try:
        return ImageFont.truetype(font_path, size)
    except OSError as exc:
        raise RuntimeError(
            f"No Tamil-capable font found (failed to load '{font_path}': {exc})"
        ) from exc


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if not current or font.getlength(trial) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [text]


def _phrase_cues(text, start, duration, width, font_path, font_size, word_timestamps=None,
                 horizontal_margin=0.08):
    """Fit phrase cues to two measured lines; return times relative to the clip."""
    words = str(text or "").split()
    if not words:
        return []
    scale = FONT_SIZE_SCALE.get(str(font_size).lower(), FONT_SIZE_SCALE["medium"])
    font = _load_font(font_path, max(20, int(width * scale)))
    max_width = int(width * (1 - 2 * horizontal_margin - 0.06))
    chunks = []
    current = []
    for word in words:
        candidate = current + [word]
        if current and len(_wrap_text(" ".join(candidate), font, max_width)) > 2:
            chunks.append(current)
            current = [word]
        else:
            current = candidate
        if word.endswith((".", "!", "?", "।", ";", ":")) and current:
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    counts = [len(chunk) for chunk in chunks]
    offsets = [0]
    for count in counts:
        offsets.append(offsets[-1] + count)
    exact = (isinstance(word_timestamps, list) and len(word_timestamps) == len(words)
             and all(isinstance(item, dict) and "start" in item and "end" in item
                     for item in word_timestamps))
    cues = []
    for index, chunk in enumerate(chunks):
        if exact:
            begin = float(word_timestamps[offsets[index]]["start"])
            end = float(word_timestamps[offsets[index + 1] - 1]["end"])
        else:
            begin = duration * offsets[index] / len(words)
            end = duration * offsets[index + 1] / len(words)
        if 0 <= begin < end <= duration + 0.02:
            cues.append((start + begin, start + end, "\n".join(_wrap_text(" ".join(chunk), font, max_width))))
    return cues


def _parse_color(name: Optional[str]) -> Tuple[int, int, int]:
    """Turn a color name (or ``#rrggbb``) into an RGB tuple."""
    if not name:
        return (255, 255, 255)
    key = str(name).strip().lower()
    if key in SUBTITLE_COLORS:
        return SUBTITLE_COLORS[key]
    if key.startswith("#") and len(key) == 7:
        try:
            return tuple(int(key[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
        except ValueError:
            pass
    return (255, 255, 255)


def _render_subtitle(
    text: str,
    max_width: int,
    font_path: Optional[str],
    font_size: str = "medium",
    font_color: Optional[str] = "white",
    bg_color: str = "black",
) -> Image.Image:
    """Render Tamil subtitle text to a transparent RGBA image.

    A semi-transparent black box sits behind the text so Tamil lines stay
    readable over bright Manhwa panels. Pass ``bg_color="none"`` to skip it.
    """
    scale = FONT_SIZE_SCALE.get(str(font_size).lower(), FONT_SIZE_SCALE["medium"])
    font = _load_font(font_path, max(20, int(max_width * scale)))
    text_rgb = _parse_color(font_color)
    font_size = font.size if hasattr(font, "size") else max(20, int(max_width * scale))
    lines = _wrap_text(text or "", font, max_width)

    ascent, descent = font.getmetrics()
    line_height = ascent + descent + int(font_size * 0.18)
    pad = int(font_size * 0.5)

    text_width = max(int(font.getlength(line)) for line in lines)
    img_w = text_width + pad * 2
    img_h = line_height * len(lines) + pad * 2

    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if str(bg_color).lower() != "none":
        draw.rounded_rectangle(
            [(0, 0), (img_w - 1, img_h - 1)],
            radius=int(font_size * 0.35),
            fill=(0, 0, 0, 175),
        )

    y = pad
    for line in lines:
        line_width = int(font.getlength(line))
        x = (img_w - line_width) // 2
        draw.text((x, y), line, font=font, fill=(*text_rgb, 255))
        y += line_height

    return img


def _dark_gradient(width: int, height: int) -> Image.Image:
    top = np.array([10, 10, 16], dtype=np.float32)
    bottom = np.array([34, 34, 52], dtype=np.float32)
    ramp = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    arr = top[None, None, :] + (bottom - top)[None, None, :] * ramp
    arr = np.repeat(arr, width, axis=1).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _block_focus(block: dict) -> Optional[Tuple[float, float]]:
    """Read a normalized ``(center_x, center_y)`` focus point from a block."""
    center_x = block.get("center_x")
    center_y = block.get("center_y")
    if center_x is None or center_y is None:
        return None
    try:
        focus_x = float(center_x)
        focus_y = float(center_y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(focus_x) and math.isfinite(focus_y)):
        return None
    return (
        min(max(focus_x, 0.0), 1.0),
        min(max(focus_y, 0.0), 1.0),
    )


def _map_focus_to_backdrop(
    focus: Tuple[float, float],
    image_path: str,
    size: Tuple[int, int],
) -> Tuple[float, float]:
    """Map a source-image focus point into the blurred-backdrop canvas.

    The foreground panel is fit-contained (``decrease``) and centred over the
    blurred background, so its normalized coordinates occupy a sub-rectangle of
    the output frame.
    """
    try:
        with Image.open(image_path) as img:
            src_w, src_h = img.size
    except Exception:  # noqa: BLE001
        return focus
    width, height = size
    if src_w <= 0 or src_h <= 0:
        return focus
    scale = min(width / float(src_w), height / float(src_h))
    fg_w, fg_h = src_w * scale, src_h * scale
    off_x, off_y = (width - fg_w) / 2.0, (height - fg_h) / 2.0
    fx = (off_x + focus[0] * fg_w) / width
    fy = (off_y + focus[1] * fg_h) / height
    return (
        min(max(fx, 0.0), 1.0),
        min(max(fy, 0.0), 1.0),
    )


def _synthesize_bgm(mood: str, sr: int = BGM_SAMPLE_RATE, seconds: float = BGM_SECONDS) -> np.ndarray:
    """Build a short stereo ambient loop with numpy. No samples, no downloads."""
    n = max(1, int(sr * seconds))
    t = np.arange(n, dtype=np.float32) / sr

    if mood == "action":
        bpm = 132.0
        step = 60.0 / bpm / 2.0
        pattern = [0, 3, 7, 3, 0, 7, 10, 7]
        tones = [110.0 * 2 ** (note / 12.0) for note in pattern]
        track = np.zeros(n, dtype=np.float32)
        for k in range(int(seconds / step) + 1):
            start = int(k * step * sr)
            if start >= n:
                break
            seg = np.arange(min(n - start, int(0.22 * sr)), dtype=np.float32) / sr
            tone = 0.32 * np.sin(2 * np.pi * tones[k % len(tones)] * seg) * np.exp(-seg * 9)
            if k % 4 == 0:
                tone = tone + 0.45 * np.sin(2 * np.pi * 52.0 * seg) * np.exp(-seg * 18)
            track[start : start + len(seg)] += tone
        pad = 0.10 * np.sin(2 * np.pi * 82.41 * t) + 0.06 * np.sin(2 * np.pi * 123.47 * t)
        track = track * 0.8 + pad
    elif mood == "suspense":
        drone = 0.34 * np.sin(2 * np.pi * 55.0 * t) + 0.26 * np.sin(2 * np.pi * 58.27 * t)
        swell = 0.45 + 0.35 * np.sin(2 * np.pi * 0.04 * t)
        high = 0.05 * np.sin(2 * np.pi * 466.16 * t) * np.maximum(0.0, np.sin(2 * np.pi * 0.03 * t))
        track = drone * swell + high
        for k in range(int(seconds / 8.0) + 1):
            start = int(k * 8.0 * sr)
            if start >= n:
                break
            seg = np.arange(min(n - start, int(0.6 * sr)), dtype=np.float32) / sr
            track[start : start + len(seg)] += 0.22 * np.sin(2 * np.pi * 44.0 * seg) * np.exp(-seg * 5)
        track = track.astype(np.float32)
    else:  # calm
        pad = (
            0.30 * np.sin(2 * np.pi * 110.0 * t)
            + 0.20 * np.sin(2 * np.pi * 164.81 * t + 0.6)
            + 0.14 * np.sin(2 * np.pi * 220.0 * t)
            + 0.07 * np.sin(2 * np.pi * 329.63 * t)
        )
        swell = 0.55 + 0.40 * np.sin(2 * np.pi * 0.09 * t - np.pi / 2)
        air = 0.03 * np.sin(2 * np.pi * 523.25 * t) * np.sin(2 * np.pi * 0.05 * t)
        track = (pad * swell + air).astype(np.float32)

    peak = float(np.max(np.abs(track))) or 1.0
    track = track / peak * 0.7
    fade = min(n // 2, int(sr * 0.8))
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        track[:fade] *= ramp
        track[-fade:] *= ramp[::-1]
    return np.stack([track, track], axis=1).astype(np.float32)


def ensure_bgm_track(mood: str) -> Optional[str]:
    """Return a BGM file for ``mood``, generating a free ambient loop if needed."""
    if mood not in BGM_MOODS:
        return None
    for ext in (".mp3", ".wav"):
        path = os.path.join(BGM_DIR, f"{mood}{ext}")
        if os.path.exists(path):
            return path

    path = os.path.join(BGM_DIR, f"{mood}.wav")
    try:
        os.makedirs(BGM_DIR, exist_ok=True)
        data = _synthesize_bgm(mood)
        with wave.open(path, "wb") as handle:
            handle.setnchannels(2)
            handle.setsampwidth(2)
            handle.setframerate(BGM_SAMPLE_RATE)
            handle.writeframes((data * 32767.0).astype(np.int16).tobytes())
    except (OSError, ValueError):
        return None
    return path


def _volume_gain(volume: float) -> float:
    """Accept 0-1 or 0-100 values and clamp them to a safe gain."""
    try:
        value = float(volume)
    except (TypeError, ValueError):
        value = 0.12
    gain = value / 100.0 if value > 1 else value
    return max(0.0, min(gain, 1.0))


def _format_timestamp(seconds: float, vtt: bool = False) -> str:
    """Format ``seconds`` as an SRT (``,``) or WebVTT (``.``) timestamp."""
    try:
        total_ms = max(0, int(round(float(seconds) * 1000.0)))
    except (TypeError, ValueError):
        total_ms = 0
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    sep = "." if vtt else ","
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{millis:03d}"


def _as_panel_index(block: dict) -> Optional[int]:
    """Parse a block's ``panel_index`` to an int, or ``None`` when absent."""
    value = block.get("panel_index")
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _normalize_editor_mode(value) -> str:
    mode = str(value or "auto").strip().lower()
    return mode if mode in EDITOR_MODES else "auto"


def _normalize_style_preset(value) -> str:
    preset = str(value or "default").strip().lower()
    if preset not in STYLE_PRESETS:
        raise ValueError(
            f"Unsupported style_preset: {value!r}. Expected one of {', '.join(STYLE_PRESETS)}"
        )
    return preset


def _normalize_tempo(value, default: float = 1.0) -> float:
    try:
        tempo = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(tempo) or tempo <= 0:
        return default
    return min(max(tempo, 0.5), 2.0)


def _normalize_silent_duration(value) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return SILENT_PANEL_SECONDS
    if not math.isfinite(seconds) or seconds <= 0:
        return SILENT_PANEL_SECONDS
    return seconds


def _item_duration(
    block: dict,
    audio: Optional[dict],
    silent_duration: float = SILENT_PANEL_SECONDS,
    editor_mode: str = "auto",
) -> float:
    """Return the exact on-screen duration for one sequence item.

    Manual editor blocks may override a voiced line with ``custom_duration``
    (padding or trimming the clip via FFmpeg ``apad``/``atrim``).
    """
    if audio is None:
        return max(_normalize_silent_duration(silent_duration), 0.1)
    try:
        duration = float(audio.get("duration") or 1.0)
    except (TypeError, ValueError):
        duration = 1.0
    if not math.isfinite(duration) or duration <= 0:
        duration = 1.0
    if editor_mode == "manual":
        override = block.get("custom_duration")
        if override is not None and str(override).strip() != "":
            try:
                value = float(override)
            except (TypeError, ValueError):
                value = 0.0
            if math.isfinite(value) and value > 0:
                duration = value
    return max(duration, 0.01)


def _discover_panel_images(blocks: List[dict]) -> dict:
    """Find ``panel_NNNN`` images next to block panels (for silent gaps)."""
    folders = set()
    for block in blocks:
        image_path = str(block.get("image_path") or "").strip()
        if image_path and os.path.isfile(image_path):
            folders.add(os.path.dirname(os.path.abspath(image_path)))
    found: dict = {}
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            match = _PANEL_FILE_RE.match(name)
            if not match:
                continue
            index = int(match.group(1))
            if index not in found:
                found[index] = os.path.join(folder, name)
    return found


def _ordered_manhwa_blocks(blocks: List[dict]) -> List[dict]:
    """Order manhwa blocks by ``panel_index`` (stable within a panel)."""
    if not any(_as_panel_index(block) is not None for block in blocks):
        return list(blocks)
    indexed = []
    for position, block in enumerate(blocks):
        panel = _as_panel_index(block)
        key = panel if panel is not None else 10 ** 9
        indexed.append((key, position, block))
    indexed.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in indexed]


def _panel_sequence(
    blocks: List[dict],
    audio_results: List[dict],
    mode: str,
    include_silent_panels: bool = True,
):
    """Return ordered ``(block, audio_or_None)`` items for the whole video.

    Manhwa chapters keep every panel in exact ``panel_index`` order: panels
    with voiced dialogue play their lines, and panels without any audio become
    silent art beats. Missing gaps between referenced ``panel_NNNN`` files are
    filled with silent panels too. Book mode keeps audio-driven behaviour.
    """
    audio_by_id = {audio.get("id"): audio for audio in audio_results}
    if mode != "manhwa":
        block_by_id = {block.get("id"): block for block in blocks}
        return [
            (block_by_id.get(audio.get("id"), {}), audio)
            for audio in audio_results
        ]

    ordered = _ordered_manhwa_blocks(blocks)
    max_numeric = max(
        (
            panel
            for panel in (_as_panel_index(block) for block in ordered)
            if panel is not None
        ),
        default=-1,
    )
    next_pseudo = max_numeric + 1
    numeric_panels = set()
    entries = []
    for position, block in enumerate(ordered):
        panel = _as_panel_index(block)
        if panel is None:
            panel = next_pseudo
            next_pseudo += 1
        else:
            numeric_panels.add(panel)
        entries.append((panel, position, block))

    if include_silent_panels and numeric_panels:
        discovered = _discover_panel_images(ordered)
        if discovered:
            low, high = min(numeric_panels), max(numeric_panels)
            for panel in range(low, high + 1):
                if panel in numeric_panels or panel not in discovered:
                    continue
                entries.append(
                    (
                        panel,
                        -1,
                        {
                            "id": f"silent-panel-{panel}",
                            "image_path": discovered[panel],
                            "panel_index": panel,
                            "silent": True,
                            "original_text": "",
                            "tamil_text": "",
                            "speaker": "Narrator",
                            "center_x": 0.5,
                            "center_y": 0.5,
                        },
                    )
                )
    entries.sort(key=lambda item: (item[0], item[1]))

    items = []
    used_ids = set()
    for _panel, _position, block in entries:
        audio = audio_by_id.get(block.get("id"))
        if audio is not None:
            used_ids.add(block.get("id"))
        if block.get("silent"):
            audio = None
        is_silent = audio is None
        if not include_silent_panels and is_silent:
            continue
        items.append((block, audio))
    for audio in audio_results:
        if audio.get("id") not in used_ids:
            items.append(({}, audio))
    return items


def _subtitle_cues(
    blocks: List[dict],
    audio_results: List[dict],
    mode: str = "manhwa",
    include_silent_panels: bool = True,
    editor_mode: str = "auto",
    silent_duration: float = SILENT_PANEL_SECONDS,
    tempo: float = 1.0,
    width: Optional[int] = None,
    font_path: Optional[str] = None,
    font_size: str = "medium",
) -> List[Tuple[float, float, str]]:
    """Build ``(start, end, text)`` cues timed to each rendered segment."""
    editor_mode = _normalize_editor_mode(editor_mode)
    silent_duration = _normalize_silent_duration(silent_duration)
    tempo = _normalize_tempo(tempo)
    cues: List[Tuple[float, float, str]] = []
    cursor = 0.0
    for block, audio in _panel_sequence(
        blocks, audio_results, mode, include_silent_panels
    ):
        if audio is None:
            cursor += silent_duration
            continue
        duration = _item_duration(block, audio, silent_duration, editor_mode) / tempo
        if block.get("translation_failed") and not str(block.get("tamil_text") or "").strip():
            cursor += duration
            continue
        text = (
            block.get("tamil_text")
            or audio.get("text")
            or block.get("original_text")
            or ""
        )
        text = " ".join(str(text).split())
        if text in _PLACEHOLDER_TRANSLATIONS:
            cursor += duration
            continue
        if text:
            if width and font_path:
                cues.extend(_phrase_cues(text, cursor, duration, width, font_path, font_size,
                                         (audio or {}).get("word_timestamps")))
            else:
                cues.append((cursor, cursor + duration, text))
        cursor += duration
    return cues


def write_subtitles(
    blocks: List[dict],
    audio_results: List[dict],
    output_dir: str,
    base_name: str,
    mode: str = "manhwa",
    include_silent_panels: bool = True,
    editor_mode: str = "auto",
    silent_duration: float = SILENT_PANEL_SECONDS,
    tempo: float = 1.0,
    scale: float = 1.0,
    cue_override: Optional[List[Tuple[float, float, str]]] = None,
    width: Optional[int] = None,
    font_path: Optional[str] = None,
    font_size: str = "medium",
) -> Tuple[str, str]:
    """Write sentence-level ``.srt`` and ``.vtt`` tracks next to the exports."""
    os.makedirs(output_dir, exist_ok=True)
    cues = cue_override if cue_override is not None else _subtitle_cues(
        blocks,
        audio_results,
        mode,
        include_silent_panels,
        editor_mode=editor_mode,
        silent_duration=silent_duration,
        tempo=tempo,
        width=width,
        font_path=font_path,
        font_size=font_size,
    )
    if scale and abs(float(scale) - 1.0) > 1e-4:
        factor = max(0.01, float(scale))
        cues = [(start * factor, end * factor, text) for start, end, text in cues]

    srt_path = os.path.join(output_dir, f"{base_name}.srt")
    vtt_path = os.path.join(output_dir, f"{base_name}.vtt")

    srt_lines: List[str] = []
    for index, (start, end, text) in enumerate(cues, start=1):
        srt_lines.append(str(index))
        srt_lines.append(f"{_format_timestamp(start)} --> {_format_timestamp(end)}")
        srt_lines.append(text)
        srt_lines.append("")
    with open(srt_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(srt_lines))

    vtt_lines: List[str] = ["WEBVTT", ""]
    for start, end, text in cues:
        vtt_lines.append(
            f"{_format_timestamp(start, vtt=True)} --> {_format_timestamp(end, vtt=True)}"
        )
        vtt_lines.append(text)
        vtt_lines.append("")
    with open(vtt_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(vtt_lines))

    return srt_path, vtt_path


def _find_ffmpeg() -> Optional[str]:
    """Locate FFmpeg on PATH, in the installed WinGet build, or imageio bundle."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        winget_root = os.path.join(
            local_app_data, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*"
        )
        for package_dir in sorted(glob.glob(winget_root)):
            matches = glob.glob(
                os.path.join(package_dir, "*", "bin", "ffmpeg.exe")
            )
            if matches and os.path.isfile(matches[0]):
                return matches[0]
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def _find_ffprobe() -> Optional[str]:
    """Locate ffprobe beside the selected FFmpeg or in the same WinGet build."""
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ffmpeg = _find_ffmpeg()
    if ffmpeg:
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = os.path.join(os.path.dirname(ffmpeg), name)
            if os.path.isfile(candidate):
                return candidate
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        winget_root = os.path.join(
            local_app_data, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*"
        )
        for package_dir in sorted(glob.glob(winget_root)):
            matches = glob.glob(
                os.path.join(package_dir, "*", "bin", "ffprobe.exe")
            )
            if matches and os.path.isfile(matches[0]):
                return matches[0]
    return None


_ENCODER_CACHE: dict = {}
_NVENC_DISABLED = False

_FFMPEG_CREATIONFLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
_FFMPEG_THREADS = ["-threads", "4"]
_LIBX264_PARAMS = [
    "-preset",
    "ultrafast",
    "-crf",
    "24",
    "-tune",
    "stillimage",
    "-threads",
    "4",
]
_SEGMENT_WORKERS = 1


class RenderCancelled(RuntimeError):
    """Raised when ``POST /api/render-cancel`` stops an active export."""


_RENDER_LOCK = threading.RLock()
_RENDER_CANCEL = threading.Event()
_RENDER_STARTED_MONO = 0.0
_RENDER_STATE: Dict = {
    "active": False,
    "stage": "idle",
    "completed_segments": 0,
    "total_segments": 0,
    "prepare_completed": 0,
    "prepare_total": 0,
    "message": "",
    "cancelled": False,
    "error": None,
    "video_path": None,
    "started_at": None,
    "finished_at": None,
    "updated_at": None,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _set_render_state(**fields) -> None:
    with _RENDER_LOCK:
        _RENDER_STATE.update(fields)
        _RENDER_STATE["updated_at"] = _now_iso()


def begin_prepare(total_lines: int = 0) -> None:
    """Start render tracking during audio/panel preparation.

    Called by ``/api/render`` *before* TTS synthesis so ``/api/render-status``
    can report live per-line counts instead of a frozen "preparing" label.
    """
    global _RENDER_STARTED_MONO
    _RENDER_CANCEL.clear()
    _RENDER_STARTED_MONO = time.monotonic()
    now = _now_iso()
    with _RENDER_LOCK:
        _RENDER_STATE.update(
            active=True,
            stage="preparing",
            completed_segments=0,
            total_segments=0,
            prepare_completed=0,
            prepare_total=max(0, int(total_lines)),
            message="Preparing audio and panels…",
            cancelled=False,
            error=None,
            video_path=None,
            started_at=now,
            finished_at=None,
            updated_at=now,
        )


def set_prepare_progress(
    completed: int,
    total: Optional[int] = None,
    message: Optional[str] = None,
) -> None:
    """Update live preparation counts during TTS generation / panel checks."""
    with _RENDER_LOCK:
        _RENDER_STATE["stage"] = "preparing"
        _RENDER_STATE["prepare_completed"] = max(0, int(completed))
        if total is not None:
            _RENDER_STATE["prepare_total"] = max(0, int(total))
        if message is not None:
            _RENDER_STATE["message"] = str(message)
        _RENDER_STATE["updated_at"] = _now_iso()


def abort_prepare(message: str = "Preparation failed") -> None:
    """Mark preparation as failed so polling UIs stop on a real error."""
    _RENDER_CANCEL.clear()
    _set_render_state(
        active=False,
        stage="error",
        error=str(message),
        message=str(message),
        finished_at=_now_iso(),
    )


def _begin_render() -> None:
    global _RENDER_STARTED_MONO
    _RENDER_CANCEL.clear()
    now = _now_iso()
    with _RENDER_LOCK:
        already_active = bool(_RENDER_STATE.get("active"))
        if not already_active or not _RENDER_STARTED_MONO:
            _RENDER_STARTED_MONO = time.monotonic()
        _RENDER_STATE.update(
            active=True,
            stage="preparing",
            completed_segments=0,
            total_segments=0,
            prepare_completed=0,
            prepare_total=0,
            message="Preparing panels…",
            cancelled=False,
            error=None,
            video_path=None,
            started_at=(_RENDER_STATE.get("started_at") if already_active else now) or now,
            finished_at=None,
            updated_at=now,
        )


def _check_cancel() -> None:
    if _RENDER_CANCEL.is_set():
        raise RenderCancelled("Render cancelled by user")


def get_render_status() -> Dict:
    """Snapshot of the active/last export for the render-status endpoint."""
    with _RENDER_LOCK:
        status = dict(_RENDER_STATE)
    status["cancel_requested"] = bool(status.get("active") and _RENDER_CANCEL.is_set())
    status["can_cancel"] = bool(status.get("active"))
    if status.get("active") and _RENDER_STARTED_MONO:
        status["elapsed_seconds"] = round(time.monotonic() - _RENDER_STARTED_MONO, 2)
    else:
        status["elapsed_seconds"] = None
    return status


def request_render_cancel() -> Dict:
    """Set the cancel flag so segment workers abort at the next boundary."""
    with _RENDER_LOCK:
        active = bool(_RENDER_STATE.get("active"))
        if active:
            _RENDER_CANCEL.set()
            _RENDER_STATE["updated_at"] = _now_iso()
    status = get_render_status()
    if active:
        status["cancel_requested"] = True
    return status


def has_encoder(name: str) -> bool:
    """Return True if the local FFmpeg build lists the given encoder."""
    key = str(name)
    if key in _ENCODER_CACHE:
        return _ENCODER_CACHE[key]
    ffmpeg = _find_ffmpeg()
    available = False
    if ffmpeg:
        try:
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", *_FFMPEG_THREADS, "-encoders"],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=_FFMPEG_CREATIONFLAGS,
            )
            listing = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            available = key in listing
        except Exception:  # noqa: BLE001
            available = False
    _ENCODER_CACHE[key] = available
    return available


def _video_codec_params() -> Tuple[str, List[str], bool]:
    """Pick an H.264 encoder and matching params, preferring NVENC."""
    if not _NVENC_DISABLED and has_encoder("h264_nvenc"):
        return (
            "h264_nvenc",
            ["-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"],
            True,
        )
    return ("libx264", list(_LIBX264_PARAMS), False)


def _run_ffmpeg(ffmpeg: str, args: List[str], description: str, cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    """Run one FFmpeg pass, raising a RuntimeError with the stderr tail on failure.

    Uses ``Popen`` + short ``communicate`` polls so a pending
    ``POST /api/render-cancel`` can terminate the active FFmpeg child promptly
    while still keeping ``CREATE_NO_WINDOW`` on Windows.
    """
    command = [ffmpeg, *_FFMPEG_THREADS, *args]
    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
            creationflags=_FFMPEG_CREATIONFLAGS,
        )
    except OSError as exc:
        raise RuntimeError(f"{description} failed to start: {exc}") from exc

    try:
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if _RENDER_CANCEL.is_set():
                    proc.terminate()
                    try:
                        proc.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.communicate()
                    raise RenderCancelled(f"{description} cancelled")
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.communicate(timeout=5)
            except Exception:  # noqa: BLE001
                pass

    if proc.returncode != 0:
        tail = (stderr or stdout or "").strip()[-2000:]
        raise RuntimeError(f"{description} failed: {tail or 'ffmpeg exited ' + str(proc.returncode)}")
    return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)


def _available_export_name(name: str, video_dir: str, audio_dir: str) -> str:
    """Keep successful exports when a later render uses the same title."""
    for index in range(10000):
        candidate = name if index == 0 else f"{name}_{index}"
        if not any(os.path.exists(os.path.join(folder, f"{candidate}.{ext}"))
                   for folder, extensions in ((video_dir, ("mp4", "srt", "vtt")),
                                              (audio_dir, ("mp3", "srt", "vtt")))
                   for ext in extensions):
            return candidate
    raise RuntimeError("Too many exports with the same title")


_FILTER_CACHE: dict = {}


def _has_filter(name: str) -> bool:
    """Return True if the local FFmpeg build lists the given filter."""
    key = str(name)
    if key in _FILTER_CACHE:
        return _FILTER_CACHE[key]
    ffmpeg = _find_ffmpeg()
    available = False
    if ffmpeg:
        try:
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", *_FFMPEG_THREADS, "-filters"],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=_FFMPEG_CREATIONFLAGS,
            )
            available = key in f"{proc.stdout or ''}\n{proc.stderr or ''}"
        except Exception:  # noqa: BLE001
            available = False
    _FILTER_CACHE[key] = available
    return available


def _concat_entry(path) -> str:
    """One ``file '...'`` line for an FFmpeg concat-demuxer list file."""
    absolute = str(os.path.abspath(str(path))).replace("\\", "/")
    return "file '" + absolute.replace("'", "'\\''") + "'\n"


def _remove_file_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _make_fallback_background(path: str) -> str:
    """Write a small dark-gradient PNG used when a panel/cover is missing."""
    img = _dark_gradient(512, 512)
    try:
        img.save(path)
    finally:
        img.close()
    return path


def _write_silent_wav(path: str, seconds: float = SILENT_PANEL_SECONDS + 0.5) -> str:
    """Write a stereo silent WAV file used for panels without dialogue."""
    frames = max(1, int(round(max(float(seconds), 0.1) * SILENT_WAV_SAMPLE_RATE)))
    with wave.open(path, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SILENT_WAV_SAMPLE_RATE)
        handle.writeframes(b"\x00\x00\x00\x00" * frames)
    return path


def _subtitle_layout(text: str, width: int, font_path: Optional[str], font_size: str):
    """Wrap subtitle ``text`` and return ``(lines, font_px, line_height)``.

    Only font metrics are measured here (one small Pillow font object); no
    full-frame subtitle image is rendered into memory.
    """
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return [], 0, 0
    scale = FONT_SIZE_SCALE.get(str(font_size).lower(), FONT_SIZE_SCALE["medium"])
    font_px = max(20, int(width * 0.86 * scale))
    font = _load_font(font_path, font_px)
    try:
        lines = _wrap_text(cleaned, font, int(width * 0.86))
        ascent, descent = font.getmetrics()
    finally:
        del font
    line_height = int(ascent + descent + font_px * 0.18)
    return lines, font_px, line_height


def _file_signature(path: str) -> tuple:
    """Return ``(abspath, size, mtime_ns)`` so a cache key invalidates on edits."""
    absolute = os.path.abspath(str(path))
    try:
        stat = os.stat(absolute)
        return (absolute, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return (absolute, None, None)


def _segment_cache_key(
    *,
    image_path: str,
    audio_path: str,
    duration: float,
    zoom_preset: str,
    tamil_text: str,
    subtitle_style: dict,
    render_params: dict,
) -> str:
    """Hash everything that affects a segment's encoded bytes."""
    payload = {
        "image": _file_signature(image_path),
        "audio": _file_signature(audio_path),
        "duration": round(float(duration), 6),
        "zoom_preset": zoom_preset,
        "tamil_text": tamil_text,
        "subtitle_style": subtitle_style,
        "render": render_params,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _render_segment(
    ffmpeg: str,
    *,
    image_path: str,
    darken_cover: bool,
    audio_path: str,
    segment_path: str,
    segments_dir: str,
    index: int,
    frames: int,
    fps: int,
    size: Tuple[int, int],
    font_path: Optional[str],
    font_filter_name: str,
    subtitle_text: str,
    font_size: str,
    font_color: str,
    mode: str,
    zoom: float,
    focus: Tuple[float, float],
    start_focus: Tuple[float, float],
    static: bool = False,
    style_preset: str = "default",
    backdrop: bool = False,
    caption_position: str = "auto",
    tempo: float = 1.0,
    subtitle_cues: Optional[List[Tuple[float, float, str]]] = None,
    vertical_margin: float = 0.06,
) -> None:
    """Render ONE dialogue line to ``segment_path`` with a direct FFmpeg pass.

    Fast path: the still is scaled/cropped directly at the target resolution
    (no 2x intermediate upscale).  ``static=True`` (silent panels / zero zoom)
    encodes a clean looped still with ``-loop 1 -framerate <fps> -t <dur>``;
    zoomed lines use ``zoompan`` at target resolution instead, panning in from
    ``start_focus`` when consecutive lines share a panel.  Tamil subtitles are
    burned in with ``drawtext`` and the line's audio is trimmed/padded to the
    exact duration so every segment concatenates with ``-c copy``.  Temporary
    subtitle files are removed and ``gc.collect()`` runs before returning.
    """
    width, height = size
    duration = frames / float(fps)
    lines, font_px, line_height = _subtitle_layout(subtitle_text, width, font_path, font_size)
    if subtitle_cues:
        lines = [line for _, _, phrase in subtitle_cues for line in phrase.split("\n")]
    rgb = _parse_color(font_color)
    color_hex = "#{:02x}{:02x}{:02x}".format(*rgb)

    text_files: List[str] = []
    try:
        for line_no, line in enumerate(lines):
            txt_path = os.path.join(segments_dir, f"seg_{index:04d}_sub_{line_no}.txt")
            with open(txt_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
            text_files.append(txt_path)

        if frames <= 1:
            start_focus = focus
        denom = max(frames - 1, 1)
        zoom_expr = f"1+{zoom:.6f}*min(on/{denom},1)" if zoom > 0 else "1"
        fx_expr = f"({start_focus[0]:.6f}+({focus[0] - start_focus[0]:.6f})*min(on/{denom},1))"
        fy_expr = f"({start_focus[1]:.6f}+({focus[1] - start_focus[1]:.6f})*min(on/{denom},1))"
        zoompan_filter = (
            f"zoompan=z='{zoom_expr}':x='(iw-iw/zoom)*{fx_expr}':y='(ih-ih/zoom)*{fy_expr}'"
            f":d={frames}:s={width}x{height}:fps={fps}"
        )
        darken = ",eq=brightness=-0.18:saturation=0.85" if darken_cover else ""
        base = (
            # Fit the whole panel/bubble inside the frame with letterbox padding
            # instead of cropping wide webtoon bubbles at the edges.
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black{darken}"
        )
        if backdrop:
            # Blurred/darkened panel fills the frame; sharp panel is fit-contained
            # and centred on top (classic YouTube recap widescreen framing).
            bg_chain = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},boxblur=20:2,"
                f"eq=brightness=-0.28:saturation=0.85"
            )
            fg_chain = (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease"
            )
            if static or zoom <= 0:
                chains = [
                    f"[0:v]split=2[bgsrc][fgsrc];"
                    f"[bgsrc]{bg_chain}[bg];"
                    f"[fgsrc]{fg_chain}[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v0]"
                ]
                image_input = [
                    "-loop", "1", "-framerate", str(fps),
                    "-t", f"{duration:.6f}",
                    "-i", str(image_path),
                ]
            else:
                chains = [
                    f"[0:v]split=2[bgsrc][fgsrc];"
                    f"[bgsrc]{bg_chain}[bg];"
                    f"[fgsrc]{fg_chain}[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
                    f"{zoompan_filter},setsar=1,format=yuv420p[v0]"
                ]
                image_input = ["-i", str(image_path)]
        elif static or zoom <= 0:
            chains = [
                f"[0:v]{base},setsar=1,format=yuv420p[v0]"
            ]
            image_input = [
                "-loop", "1", "-framerate", str(fps),
                "-t", f"{duration:.6f}",
                "-i", str(image_path),
            ]
        else:
            chains = [
                f"[0:v]{base},"
                f"{zoompan_filter},setsar=1,format=yuv420p[v0]"
            ]
            image_input = ["-i", str(image_path)]

        border_w = 0
        shadow = 0
        box_enabled = True
        box_alpha = 0.68
        if style_preset == "tamil_recap":
            border_w = max(4, int(round(font_px * 0.09)))
            shadow = max(2, int(round(font_px * 0.06)))
            box_enabled = False
        elif style_preset == "shorts_vertical":
            border_w = max(3, int(round(font_px * 0.07)))
            shadow = max(2, int(round(font_px * 0.05)))
            box_enabled = True
            box_alpha = 0.72

        if lines:
            pad = int(font_px * 0.5)
            total_h = line_height * (max((len(cue[2].split("\n")) for cue in subtitle_cues), default=0)
                                      if subtitle_cues else len(lines))
            if caption_position == "lower_third":
                start_y = max(0, int(height * 0.68) - (total_h + pad * 2) // 2)
            elif caption_position == "center":
                start_y = max(0, (height - (total_h + pad * 2)) // 2)
            elif mode == "manhwa":
                start_y = max(0, height - total_h - pad * 2 - int(height * vertical_margin))
            else:
                start_y = max(0, (height - (total_h + pad * 2)) // 2)
            steps = []
            for line_no, txt_path in enumerate(text_files):
                local_line = line_no
                if subtitle_cues:
                    previous_lines = 0
                    for cue in subtitle_cues:
                        cue_lines = len(cue[2].split("\n"))
                        if line_no < previous_lines + cue_lines:
                            local_line = line_no - previous_lines
                            break
                        previous_lines += cue_lines
                y = start_y + pad + local_line * line_height
                drawtext = (
                    # Bare filenames only: FFmpeg runs with cwd=segments_dir, so
                    # no drive colon/space path escaping is needed in the graph.
                    # expansion=none keeps literal %/%{...} in subtitles literal.
                    f"drawtext=fontfile={font_filter_name}"
                    f":textfile={os.path.basename(txt_path)}:expansion=none"
                    f":fontsize={font_px}"
                    f":fontcolor={color_hex}"
                )
                if box_enabled:
                    drawtext += (
                        f":box=1:boxcolor=black@{box_alpha}:boxborderw={pad}"
                    )
                if border_w > 0:
                    drawtext += (
                        f":borderw={border_w}:bordercolor=black@0.95"
                    )
                if shadow > 0:
                    drawtext += (
                        f":shadowx={shadow}:shadowy={shadow}:shadowcolor=black@0.85"
                    )
                if subtitle_cues:
                    cue_index = next(i for i, cue in enumerate(subtitle_cues)
                                     if line_no < sum(len(item[2].split("\n")) for item in subtitle_cues[:i + 1]))
                    begin, end, _ = subtitle_cues[cue_index]
                    drawtext += f":enable='between(t,{begin:.3f},{end:.3f})'"
                drawtext += f":x='(w-tw)/2':y={y}"
                steps.append(drawtext)
            chains.append("[v0]" + ",".join(steps) + "[vout]")
        else:
            chains.append("[v0]null[vout]")

        tempo_filter = (
            f",atempo={tempo:.4f}" if abs(tempo - 1.0) > 1e-3 else ""
        )
        chains.append(
            f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
            f"{tempo_filter},apad,atrim=0:{duration:.6f},asetpts=PTS-STARTPTS[aout]"
        )
        # Passed inline (argv, no shell) so quoting stays safe on Windows;
        # -filter_complex_script was removed from newer FFmpeg CLI builds.
        filter_complex = ";".join(chains)

        def build_command(codec: str, params: List[str]) -> List[str]:
            return [
                "-y", "-loglevel", "error",
                *image_input,
                "-i", str(audio_path),
                "-filter_complex", filter_complex,
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", codec, *params,
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                "-fps_mode", "cfr",
                "-video_track_timescale", str(int(fps) * 1000),
                "-t", f"{duration:.6f}",
                segment_path,
            ]

        codec, params, used_nvenc = _video_codec_params()
        try:
            _run_ffmpeg(ffmpeg, build_command(codec, params), f"Rendering segment {index}", cwd=segments_dir)
        except RuntimeError as exc:
            if isinstance(exc, RenderCancelled) or not used_nvenc:
                raise
            global _NVENC_DISABLED
            _NVENC_DISABLED = True
            logger.warning("h264_nvenc segment render failed; retrying with libx264", exc_info=True)
            _run_ffmpeg(
                ffmpeg,
                build_command("libx264", list(_LIBX264_PARAMS)),
                f"Rendering segment {index}",
                cwd=segments_dir,
            )
    finally:
        for txt_path in text_files:
            _remove_file_quietly(txt_path)
        del lines, text_files
        gc.collect()


def _probe_media_duration(path: str) -> float:
    """Return the exact duration of a media file via ffprobe, or ``0.0``."""
    ffprobe = _find_ffprobe()
    if not ffprobe:
        return 0.0
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=_FFMPEG_CREATIONFLAGS,
        )
        raw = (proc.stdout or "").strip()
        if proc.returncode == 0 and raw:
            seconds = float(raw)
            if math.isfinite(seconds) and seconds > 0:
                return seconds
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return 0.0


def _build_voice_track(
    ffmpeg: str,
    audio_results: List[dict],
    output_path: str,
    work_dir: str,
) -> str:
    """Merge per-line audio clips into one continuous MP3 for cover-only mode."""
    clips = [
        str(result.get("audio_path"))
        for result in audio_results
        if result.get("audio_path")
        and os.path.isfile(str(result.get("audio_path")))
    ]
    if not clips:
        raise ValueError("No audio clips available for the cover video")
    list_path = os.path.join(work_dir, "_cover_voice_concat.txt")
    with open(list_path, "w", encoding="utf-8", newline="\n") as handle:
        for clip in clips:
            handle.write(_concat_entry(clip))
    _run_ffmpeg(
        ffmpeg,
        [
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_path,
            "-vn",
            "-ar",
            "44100",
            "-ac",
            "1",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "4",
            output_path,
        ],
        "Merging cover voice track",
    )
    return output_path


def _render_cover_only(
    *,
    ffmpeg: str,
    blocks: List[dict],
    audio_results: List[dict],
    aspect_ratio: str,
    cover_image: Optional[str],
    output_name: str,
    fps: int,
    font_size: str,
    font_color: Optional[str],
    output_dir: Optional[str],
    audio_output_dir: Optional[str],
    editor_mode: str,
    silent_duration: float,
    draft: bool,
    full_voice_path: Optional[str],
    full_voice_cues: Optional[List[dict]],
    burned_subtitles: bool,
    tempo: float,
) -> dict:
    """Fast front-cover audiobook video: loop one cover for the full voice track.

    The cover is fit-contained (scaled down and padded, never cropped) and
    encoded with ``-tune stillimage`` + ``libx264 ultrafast``; the continuous
    Tamil narration (``full_voice_track.mp3``) supplies both audio and exact
    duration via ``-shortest``. SRT/VTT are exported regardless, and burned-in
    subtitles are optional.
    """
    video_dir = output_dir or OUTPUT_DIR
    mp3_dir = audio_output_dir or video_dir
    os.makedirs(video_dir, exist_ok=True)
    os.makedirs(mp3_dir, exist_ok=True)
    safe_name = "".join(c for c in output_name if c.isalnum() or c in ("-", "_")) or "output"
    safe_name = _available_export_name(safe_name, video_dir, mp3_dir)
    video_path = os.path.join(video_dir, f"{safe_name}.mp4")
    audio_path = os.path.join(mp3_dir, f"{safe_name}.mp3")
    size = DRAFT_SIZES[aspect_ratio] if draft else ASPECT_SIZES[aspect_ratio]
    width, height = size

    work_dir = tempfile.mkdtemp(prefix="kadhai_cover_")
    srt_path: Optional[str] = None
    vtt_path: Optional[str] = None
    _begin_render()
    try:
        _set_render_state(
            stage="cover",
            total_segments=1,
            completed_segments=0,
            message="Rendering cover with full voice…",
        )

        if cover_image and os.path.isfile(str(cover_image)):
            cover_path = os.path.abspath(str(cover_image))
        else:
            cover_path = _make_fallback_background(os.path.join(work_dir, "cover.png"))

        if (
            full_voice_path
            and os.path.isfile(str(full_voice_path))
            and os.path.getsize(str(full_voice_path)) > 0
        ):
            voice_path = os.path.abspath(str(full_voice_path))
        else:
            voice_path = _build_voice_track(
                ffmpeg,
                audio_results,
                os.path.join(work_dir, "full_voice_track.mp3"),
                work_dir,
            )

        duration = _probe_media_duration(voice_path)
        if duration <= 0 and voice_path.lower().endswith(".mp3"):
            try:
                import tts_engine
                duration = tts_engine._get_audio_duration(voice_path)
            except Exception:  # noqa: BLE001 - retain the existing fallback
                pass
        if duration <= 0:
            duration = sum(
                float(result.get("duration") or 0.0) for result in audio_results
            )
        duration = max(0.0, float(duration))

        measured_cues = None
        if full_voice_cues:
            by_id = {str(block.get("id")): block for block in blocks}
            audio_by_id = {str(item.get("id")): item for item in audio_results}
            expected_ids = [str(item.get("id")) for item in audio_results if item.get("audio_path")]
            try:
                valid = [str(cue.get("id")) for cue in full_voice_cues] == expected_ids and all(
                    str(cue.get("id")) in by_id
                    and cue.get("audio_path") in (
                        by_id[str(cue.get("id"))].get("audio_path"),
                        audio_by_id[str(cue.get("id"))].get("audio_path"),
                    )
                    and 0 <= float(cue.get("start", -1)) < float(cue.get("end", -1)) <= duration + 0.08
                    for cue in full_voice_cues
                )
            except (TypeError, ValueError, AttributeError):
                valid = False
            if valid:
                measured_cues = [
                    (float(cue["start"]), float(cue["end"]),
                     str(by_id[str(cue["id"])].get("tamil_text") or ""))
                    for cue in full_voice_cues
                ]
        scale = 1.0
        try:
            raw_cues = _subtitle_cues(
                blocks,
                audio_results,
                mode="book",
                include_silent_panels=True,
                editor_mode=editor_mode,
                silent_duration=silent_duration,
                tempo=tempo,
            )
            cue_end = max((end for _start, end, _text in raw_cues), default=0.0)
            if measured_cues is None and duration > 0 and cue_end > 0 and abs(duration - cue_end) > 0.05:
                scale = duration / cue_end
        except Exception:  # noqa: BLE001 - subtitles are best-effort
            scale = 1.0

        try:
            srt_path, vtt_path = write_subtitles(
                blocks,
                audio_results,
                video_dir,
                safe_name,
                mode="book",
                include_silent_panels=True,
                editor_mode=editor_mode,
                silent_duration=silent_duration,
                tempo=tempo,
                scale=scale,
                cue_override=measured_cues,
            )
            if os.path.abspath(mp3_dir) != os.path.abspath(video_dir):
                for source in (srt_path, vtt_path):
                    try:
                        shutil.copyfile(
                            source, os.path.join(mp3_dir, os.path.basename(source))
                        )
                    except OSError as exc:  # noqa: BLE001
                        logger.warning(
                            "Could not copy subtitle to audio dir: %s", exc
                        )
        except OSError as exc:  # noqa: BLE001
            logger.warning("Could not write subtitle tracks: %s", exc)
            srt_path = vtt_path = None

        burn = bool(burned_subtitles and srt_path and os.path.isfile(srt_path))
        subtitle_chain = ""
        if burn:
            try:
                font_path = _find_tamil_font()
                shutil.copyfile(
                    font_path, os.path.join(work_dir, os.path.basename(font_path))
                )
                shutil.copyfile(srt_path, os.path.join(work_dir, "subs.srt"))
                subtitle_chain = ",subtitles=subs.srt:fontsdir=."
            except Exception as exc:  # noqa: BLE001
                logger.warning("Could not prepare burned cover subtitles: %s", exc)
                burn = False
                subtitle_chain = ""

        filter_complex = (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,format=yuv420p{subtitle_chain}[v]"
        )
        command = [
            "-y",
            "-loglevel",
            "error",
            "-loop",
            "1",
            "-framerate",
            str(fps),
            "-i",
            cover_path,
            "-i",
            voice_path,
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "24",
            "-tune",
            "stillimage",
            "-threads",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-shortest",
        ]
        if duration > 0:
            command += ["-t", f"{duration:.6f}"]
        command += ["-movflags", "+faststart", video_path]
        _run_ffmpeg(
            ffmpeg,
            command,
            "Rendering cover audiobook video",
            cwd=work_dir,
        )

        if os.path.normcase(os.path.abspath(voice_path)) != os.path.normcase(
            os.path.abspath(audio_path)
        ):
            try:
                shutil.copyfile(voice_path, audio_path)
            except shutil.SameFileError:
                pass

        _set_render_state(
            stage="subtitles",
            completed_segments=1,
            total_segments=1,
            message="Writing subtitle files…",
        )
        _set_render_state(
            active=False,
            stage="done",
            completed_segments=1,
            total_segments=1,
            video_path=video_path,
            message="",
            finished_at=_now_iso(),
        )
    except RenderCancelled:
        _set_render_state(
            active=False,
            stage="cancelled",
            cancelled=True,
            message="",
            finished_at=_now_iso(),
        )
        raise
    except Exception as exc:  # noqa: BLE001
        _set_render_state(
            active=False,
            stage="error",
            error=str(exc),
            message="",
            finished_at=_now_iso(),
        )
        raise
    finally:
        _RENDER_CANCEL.clear()
        shutil.rmtree(work_dir, ignore_errors=True)
        gc.collect()

    return {
        "video_path": video_path,
        "audio_path": audio_path,
        "srt_path": srt_path,
        "vtt_path": vtt_path,
    }


def _synchronized_export(function):
    signature = inspect.signature(function)

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        bound = signature.bind_partial(*args, **kwargs)
        video_dir = bound.arguments.get("output_dir") or OUTPUT_DIR
        with locked(os.path.join(os.path.abspath(video_dir), ".render-transaction"), timeout=3600):
            return function(*args, **kwargs)

    return wrapper


@_synchronized_export
def _natural_pacing_audio(ffmpeg: str, source: str, cache_dir: str, duration: float) -> Tuple[str, float]:
    """Make a cached edge-trimmed copy; leave source and internal pauses intact."""
    if duration <= 0:
        return source, duration
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", source, "-af",
             "silencedetect=noise=-42dB:d=0.20", "-f", "null", os.devnull],
            capture_output=True, text=True, timeout=30,
            creationflags=_FFMPEG_CREATIONFLAGS,
        )
    except (OSError, subprocess.SubprocessError):
        return source, duration
    if result.returncode != 0:
        return source, duration
    log = result.stderr or ""
    leading = re.search(r"silence_start:\s*0(?:\.0+)?\s.*?silence_end:\s*([\d.]+)", log, re.S)
    trailing = list(re.finditer(r"silence_start:\s*([\d.]+)\s.*?silence_end:\s*([\d.]+)", log, re.S))
    start = max(0.0, float(leading.group(1)) - 0.10) if leading else 0.0
    end = duration
    if trailing:
        tail = float(trailing[-1].group(1))
        if abs(float(trailing[-1].group(2)) - duration) <= 0.08 and duration - tail >= 0.25:
            end = min(duration, tail + 0.12)
    if start < 0.15 and duration - end < 0.15:
        return source, duration
    if end - start < max(0.4, duration * 0.55):
        return source, duration
    signature = repr((_file_signature(source), round(start, 3), round(end, 3), "edge-v1"))
    key = hashlib.sha256(signature.encode("utf-8")).hexdigest()
    trim_dir = os.path.join(cache_dir, "trimmed_audio")
    os.makedirs(trim_dir, exist_ok=True)
    target = os.path.join(trim_dir, f"{key}.mp3")
    if not os.path.isfile(target) or os.path.getsize(target) < 512:
        temporary = target + ".tmp.mp3"
        try:
            _run_ffmpeg(ffmpeg, ["-y", "-loglevel", "error", "-ss", f"{start:.4f}",
                                 "-i", source, "-t", f"{end-start:.4f}",
                                 "-c:a", "libmp3lame", "-q:a", "3", temporary],
                        "Trimming outer silence")
            os.replace(temporary, target)
        except (OSError, RuntimeError):
            return source, duration
        finally:
            _remove_file_quietly(temporary)
    try:
        import tts_engine
        measured = tts_engine._get_audio_duration(Path(target))
    except Exception:  # noqa: BLE001 - use the untouched source if probing fails
        measured = 0.0
    return (target, measured) if measured > 0 else (source, duration)


def render_video(
    blocks: List[dict],
    audio_results: List[dict],
    mode: str = "manhwa",
    aspect_ratio: str = "9:16",
    cover_image: Optional[str] = None,
    output_name: str = "output",
    fps: int = 24,
    zoom: float = 0.06,
    font_size: str = "medium",
    font_color: Optional[str] = None,
    bgm_mood: str = "none",
    bgm_volume: float = 12,
    output_dir: Optional[str] = None,
    audio_output_dir: Optional[str] = None,
    workspace_dir: Optional[str] = None,
    include_silent_panels: bool = True,
    editor_mode: str = "auto",
    silent_duration: Optional[float] = None,
    draft: bool = False,
    style_preset: str = "default",
    cover_only: bool = False,
    full_voice_path: Optional[str] = None,
    burned_subtitles: bool = True,
    full_voice_cues: Optional[List[dict]] = None,
    subtitle_horizontal_margin: float = 0.08,
    subtitle_vertical_margin: float = 0.06,
    pacing_preset: str = "original",
    dialogue_gap_ms: int = 300,
    scene_transition_ms: int = 800,
) -> dict:
    """Render a video and merged audiobook, one panel segment at a time.

    Each dialogue block is rendered independently with direct FFmpeg into
    ``<workspace>/videos/segments/seg_XXXX.mp4`` (or ``<output_dir>/segments``
    when no workspace is given), then all segments are merged with a
    zero-reencode ``ffmpeg -f concat -safe 0 -c copy`` pass and the temporary
    segments folder is deleted.  Consecutive lines sharing one panel are
    rendered in sequence over that panel, each for its exact audio duration,
    panning the zoom between their bubble centres.  Optional BGM is mixed at
    low volume into the audio stream during the final concat pass.

    Segments are rendered concurrently (up to 3 FFmpeg workers, each holding
    only one image + one clip), static/silent panels skip ``zoompan`` and loop
    the still directly at target resolution, and segment bytes are cached in
    ``<videos>/segment_cache`` keyed by their inputs so unchanged lines are
    reused on retry.

    Args:
        blocks: Dialogue blocks (``id``, ``image_path``, ``tamil_text`` and
            optional normalized ``center_x``/``center_y`` bubble focus).
        audio_results: Output of :func:`tts_engine.generate_audio` (``id``,
            ``audio_path``, ``duration``, ``text``).
        mode: ``"manhwa"`` or ``"book"``.
        aspect_ratio: ``"9:16"`` (vertical), ``"16:9"`` (horizontal) or
            ``"1:1"`` (square).
        cover_image: Optional cover/background for book mode.
        output_name: Base name for the exported files.
        fps: Frames per second.
        zoom: Gentle zoom-in strength applied across each segment.
        font_size: ``"small"``, ``"medium"`` or ``"large"`` subtitle size.
        font_color: ``"white"``, ``"yellow"``, ``"cyan"`` or a hex color.
        bgm_mood: ``"none"``, ``"calm"``, ``"action"`` or ``"suspense"``.
        bgm_volume: Background music level. 0-30 (%) or 0-1.
        output_dir: Optional folder for the MP4. Defaults to ``output/``.
        audio_output_dir: Optional folder for the merged MP3. Defaults to
            ``output_dir``.
        workspace_dir: Optional workspace root; segments are written to
            ``<workspace_dir>/videos/segments`` when given.
        include_silent_panels: Insert silent art panels (``silent_duration``
            seconds each) in exact ``panel_index`` order.
        editor_mode: ``"auto"`` or ``"manual"``. Manual mode honours per-block
            ``custom_duration`` and ``zoom_preset`` overrides.
        silent_duration: Seconds to hold each silent art panel (default 1.8).
        draft: Render a lower-resolution draft (720x1280 / 1280x720 / 720x720)
            instead of full target resolution.

    Returns:
        ``{"video_path": ..., "audio_path": ..., "srt_path": ..., "vtt_path": ...}``.
    """
    subtitle_horizontal_margin = min(0.2, max(0.04, float(subtitle_horizontal_margin)))
    subtitle_vertical_margin = min(0.2, max(0.04, float(subtitle_vertical_margin)))
    if pacing_preset not in ("original", "natural"):
        raise ValueError("Unsupported pacing preset")
    if not 0 <= dialogue_gap_ms <= 5000 or not 0 <= scene_transition_ms <= 10000:
        raise ValueError("Pacing pauses are outside the allowed range")
    if mode not in ("manhwa", "book"):
        raise ValueError(f"Unsupported mode: {mode}")
    style_preset = _normalize_style_preset(style_preset)
    if style_preset in _PRESET_ASPECT:
        aspect_ratio = _PRESET_ASPECT[style_preset]
    if aspect_ratio not in ASPECT_SIZES:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    if not audio_results:
        raise ValueError("No audio results to render")
    fps = int(fps) if int(fps) > 0 else 24
    zoom = max(0.0, float(zoom))
    editor_mode = _normalize_editor_mode(editor_mode)
    if silent_duration is None or str(silent_duration).strip() == "":
        silent_duration = _PRESET_SILENT_SECONDS.get(style_preset, SILENT_PANEL_SECONDS)
    else:
        silent_duration = _normalize_silent_duration(silent_duration)
    if not font_color:
        font_color = _PRESET_DEFAULT_FONT_COLOR.get(style_preset, "white")
    backdrop = bool(_PRESET_BACKDROP.get(style_preset, False))
    caption_position = _PRESET_CAPTION_POSITION.get(style_preset, "auto")
    tempo = _normalize_tempo(_PRESET_TEMPO.get(style_preset, 1.0))

    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found on PATH or via imageio-ffmpeg")
    if mode == "book" and cover_only:
        return _render_cover_only(
            ffmpeg=ffmpeg,
            blocks=blocks,
            audio_results=audio_results,
            aspect_ratio=aspect_ratio,
            cover_image=cover_image,
            output_name=output_name,
            fps=fps,
            font_size=font_size,
            font_color=font_color,
            output_dir=output_dir,
            audio_output_dir=audio_output_dir,
            editor_mode=editor_mode,
            silent_duration=silent_duration,
            draft=draft,
            full_voice_path=full_voice_path,
            full_voice_cues=full_voice_cues,
            burned_subtitles=burned_subtitles,
            tempo=tempo,
        )
    for required in ("zoompan", "drawtext"):
        if not _has_filter(required):
            raise RuntimeError(f"FFmpeg filter '{required}' is required but unavailable")

    video_dir = output_dir or OUTPUT_DIR
    mp3_dir = audio_output_dir or video_dir
    os.makedirs(video_dir, exist_ok=True)
    os.makedirs(mp3_dir, exist_ok=True)
    if workspace_dir:
        segments_dir = os.path.join(str(workspace_dir), "videos", "segments")
    else:
        segments_dir = os.path.join(video_dir, "segments")
    if os.path.isdir(segments_dir):
        shutil.rmtree(segments_dir, ignore_errors=True)
    os.makedirs(segments_dir, exist_ok=True)

    size = DRAFT_SIZES[aspect_ratio] if draft else ASPECT_SIZES[aspect_ratio]
    font_path = _find_tamil_font()
    safe_name = "".join(c for c in output_name if c.isalnum() or c in ("-", "_")) or "output"
    safe_name = _available_export_name(safe_name, video_dir, mp3_dir)
    video_path = os.path.join(video_dir, f"{safe_name}.mp4")
    audio_path = os.path.join(mp3_dir, f"{safe_name}.mp3")
    srt_path = vtt_path = None
    fallback_bg = _make_fallback_background(os.path.join(segments_dir, "_fallback_bg.png"))
    # Copy the Tamil font next to the segments so drawtext can reference a
    # bare filename (avoids Windows drive-colon/space escaping in filtergraphs).
    font_filter_name = "_font.ttf"
    shutil.copyfile(font_path, os.path.join(segments_dir, font_filter_name))

    # Persistent per-segment cache lives beside the temp segments folder so it
    # survives workspace cleanup and is reused on Retry / single-line edits.
    cache_dir = os.path.join(os.path.dirname(os.path.abspath(segments_dir)), "segment_cache")
    os.makedirs(cache_dir, exist_ok=True)
    for stale in glob.glob(os.path.join(cache_dir, "*.tmp.mp4")):
        _remove_file_quietly(stale)

    specs: List[dict] = []
    framing_cache: Dict[str, Tuple[str, Optional[Tuple[int, int, int, int]], Tuple[int, int]]] = {}
    audio_paths: List[str] = []
    total_duration = 0.0
    _begin_render()
    try:
        silent_wav = _write_silent_wav(os.path.join(segments_dir, "_silence.wav"))
        items = _panel_sequence(blocks, audio_results, mode, include_silent_panels)
        total_items = len(items)
        logger.info("Prepared %d render items; building segments", total_items)
        set_prepare_progress(0, total_items, f"Preparing panels 0 / {total_items}…")
        previous_image: Optional[str] = None
        previous_panel: Optional[int] = None
        previous_focus: Optional[Tuple[float, float]] = None
        for index, (block, audio) in enumerate(items, start=1):
            _check_cancel()
            if index == 1 or index % 25 == 0 or index == total_items:
                set_prepare_progress(
                    index,
                    total_items,
                    f"Preparing panels {index} / {total_items}…",
                )
            audio_file = (audio or {}).get("audio_path")
            is_voiced = bool(
                audio is not None
                and audio_file
                and os.path.isfile(str(audio_file))
            )
            if audio is not None and not is_voiced:
                raise ValueError(
                    f"Audio clip missing for block {audio.get('id')}: {audio_file}"
                )
            if audio is not None and audio_file:
                block["audio_path"] = str(audio_file)

            if is_voiced:
                duration = _item_duration(
                    block, audio, silent_duration, editor_mode
                ) / tempo
                segment_audio = str(audio_file)
                manual_hold = editor_mode == "manual" and block.get("custom_duration") not in (None, "")
                speech_source_duration = float(audio.get("duration") or duration * tempo) / tempo
                if pacing_preset == "natural":
                    try:
                        import tts_engine
                        source_duration = tts_engine._get_audio_duration(Path(segment_audio))
                    except Exception:  # noqa: BLE001 - keep the supplied duration
                        source_duration = float(audio.get("duration") or duration * tempo)
                    if source_duration > 0 and not manual_hold:
                        segment_audio, measured = _natural_pacing_audio(
                            ffmpeg, segment_audio, cache_dir, source_duration)
                        duration = measured / tempo
                    elif source_duration > 0:
                        speech_source_duration = source_duration / tempo
                if block.get("translation_failed") and not str(block.get("tamil_text") or "").strip():
                    text = ""
                else:
                    text = (
                        block.get("tamil_text")
                        or audio.get("text")
                        or block.get("original_text", "")
                    )
                if str(text or "").strip() in _PLACEHOLDER_TRANSLATIONS:
                    text = ""
            else:
                # Panel without dialogue (or silent placeholder): hold for the
                # configured silent beat with silent audio and subtle motion.
                duration = silent_duration
                text = ""
                segment_audio = silent_wav

            speech_duration = duration
            if pacing_preset == "natural" and is_voiced and manual_hold:
                speech_duration = min(duration, speech_source_duration)
            if pacing_preset == "natural" and is_voiced and index < len(items):
                next_block, next_audio = items[index]
                # A silent panel or a manually held line already supplies its own beat.
                manual_hold = editor_mode == "manual" and block.get("custom_duration") not in (None, "")
                next_hold = editor_mode == "manual" and next_block.get("custom_duration") not in (None, "")
                if next_audio is not None and (block.get("pause_after_ms") is not None or not (manual_hold or next_hold)):
                    scene_change = (_as_panel_index(block) != _as_panel_index(next_block)
                                    if mode == "manhwa" else block.get("page_number") != next_block.get("page_number"))
                    requested = block.get("pause_after_ms")
                    if requested is None:
                        requested = scene_transition_ms if scene_change else dialogue_gap_ms
                    try:
                        pause_ms = float(requested)
                    except (TypeError, ValueError):
                        pause_ms = 0.0
                    duration += min(10.0, max(0.0, pause_ms / 1000.0))

            frames = max(1, math.ceil(duration * fps - 1e-9))

            darken_cover = False
            segment_zoom = zoom
            panel_index: Optional[int] = None
            preset = "bubble"
            start_focus_from_previous = False
            if mode == "manhwa":
                raw_image = block.get("image_path")
                if not raw_image or not os.path.isfile(str(raw_image)):
                    raise ValueError(
                        f"Panel image missing for block {block.get('id')}: {raw_image!r}"
                    )
                image_path = str(raw_image)
                if image_path not in framing_cache:
                    try:
                        with Image.open(image_path) as source_image:
                            original_size = source_image.size
                            boxes = [candidate.get("bbox") for candidate in blocks
                                     if candidate.get("image_path") == raw_image and candidate.get("bbox")]
                            crop = safe_gutter_crop(source_image, boxes)
                            framed = image_path
                            if crop:
                                framed = os.path.abspath(os.path.join(segments_dir, f"framed_{len(framing_cache):04d}.png"))
                                source_image.crop(crop).save(framed)
                            framing_cache[image_path] = (framed, crop, original_size)
                    except (OSError, ValueError):
                        framing_cache[image_path] = (image_path, None, (1, 1))
                image_path, crop, original_size = framing_cache[image_path]
                panel_index = _as_panel_index(block)
                if editor_mode == "manual":
                    candidate = str(block.get("zoom_preset") or "").strip().lower()
                    if candidate in ZOOM_PRESETS:
                        preset = candidate
                bubble_focus = _block_focus(block) or (0.5, 0.5)
                if crop:
                    x0, y0, x1, y1 = crop
                    bubble_focus = ((bubble_focus[0] * original_size[0] - x0) / (x1 - x0),
                                    (bubble_focus[1] * original_size[1] - y0) / (y1 - y0))
                bubble_focus = (min(0.92, max(0.08, bubble_focus[0])),
                                min(0.92, max(0.08, bubble_focus[1])))
                if preset in ("center", "wide"):
                    focus = (0.5, 0.5)
                else:
                    focus = bubble_focus
                same_panel = (
                    previous_image is not None
                    and previous_image == image_path
                    and (
                        previous_panel is None
                        or panel_index is None
                        or previous_panel == panel_index
                    )
                )
                if preset == "pan_down":
                    pan_x = 0.5
                    start_focus = (pan_x, 0.12)
                    focus = (pan_x, 0.88)
                    segment_zoom = max(zoom, 0.12)
                elif preset == "wide":
                    start_focus = focus
                    segment_zoom = 0.0
                elif same_panel and previous_focus is not None:
                    # Same panel as the previous line: glide from the previous
                    # speech bubble to this line's bubble without changing image.
                    start_focus = previous_focus
                    start_focus_from_previous = True
                else:
                    start_focus = focus
            else:
                if cover_image and os.path.isfile(str(cover_image)):
                    image_path = str(cover_image)
                    darken_cover = True
                else:
                    image_path = fallback_bg
                focus = start_focus = (0.5, 0.5)

            if backdrop:
                focus = _map_focus_to_backdrop(focus, image_path, size)
                if not start_focus_from_previous:
                    start_focus = _map_focus_to_backdrop(
                        start_focus, image_path, size
                    )

            subtitle_text = str(text or "")
            phrase_cues = (_phrase_cues(subtitle_text, 0.0, speech_duration, size[0],
                                        font_path, font_size, (audio or {}).get("word_timestamps"),
                                        subtitle_horizontal_margin)
                           if is_voiced and subtitle_text else [])
            is_static = (not is_voiced) or preset == "wide" or segment_zoom <= 0.0
            subtitle_style = {
                "font_size": font_size,
                "font_color": font_color,
                "font": _file_signature(font_path),
            }
            render_params = {
                "mode": mode,
                "style_preset": style_preset,
                "backdrop": backdrop,
                "caption_position": caption_position,
                "tempo": tempo,
                "fps": fps,
                "frames": frames,
                "size": list(size),
                "zoom": segment_zoom,
                "focus": focus,
                "start_focus": start_focus,
                "darken_cover": darken_cover,
                "static": is_static,
                "phrase_cues": phrase_cues,
                "subtitle_horizontal_margin": subtitle_horizontal_margin,
                "subtitle_vertical_margin": subtitle_vertical_margin,
            }
            cache_key = _segment_cache_key(
                image_path=str(image_path),
                audio_path=segment_audio,
                duration=duration,
                zoom_preset=preset,
                tamil_text=subtitle_text,
                subtitle_style=subtitle_style,
                render_params=render_params,
            )
            cache_path = os.path.join(cache_dir, f"{cache_key}.mp4")
            spec = {
                "index": index,
                "total": len(items),
                "is_voiced": is_voiced,
                "preset": preset,
                "duration": frames / fps,
                "cache_path": cache_path,
                "tmp_path": os.path.join(
                    cache_dir, f"{cache_key}.{index:04d}.tmp.mp4"
                ),
                "cached": os.path.isfile(cache_path)
                and os.path.getsize(cache_path) > 0,
                "kwargs": dict(
                    image_path=str(image_path),
                    darken_cover=darken_cover,
                    audio_path=segment_audio,
                    segment_path=os.path.join(
                        cache_dir, f"{cache_key}.{index:04d}.tmp.mp4"
                    ),
                    segments_dir=segments_dir,
                    index=index,
                    frames=frames,
                    fps=fps,
                    size=size,
                    font_path=font_path,
                    font_filter_name=font_filter_name,
                    subtitle_text=subtitle_text,
                    font_size=font_size,
                    font_color=font_color,
                    mode=mode,
                    zoom=segment_zoom,
                    focus=focus,
                    start_focus=start_focus,
                    static=is_static,
                    style_preset=style_preset,
                    backdrop=backdrop,
                    caption_position=caption_position,
                    tempo=tempo,
                    subtitle_cues=phrase_cues,
                    vertical_margin=subtitle_vertical_margin,
                ),
            }
            specs.append(spec)
            audio_paths.append(segment_audio)
            total_duration += frames / fps
            if mode == "manhwa":
                previous_image = image_path
                previous_panel = panel_index
                previous_focus = focus if is_voiced else None
            del block, audio, audio_file, image_path
            gc.collect()

        specs.sort(key=lambda item: item["index"])
        pending = [spec for spec in specs if not spec["cached"]]
        logger.info(
            "Starting segment render: %d segments (%d cached, %d to render)",
            len(specs),
            len(specs) - len(pending),
            len(pending),
        )
        _set_render_state(
            stage="segments",
            total_segments=len(specs),
            completed_segments=len(specs) - len(pending),
            message="",
        )
        for spec in specs:
            logger.info(
                "%s segment %d/%d (%s %.2fs, preset=%s)",
                "Reusing cached" if spec["cached"] else "Rendering",
                spec["index"],
                spec["total"],
                "dialogue" if spec["is_voiced"] else "silent",
                spec["duration"],
                spec["preset"],
            )

        def _render_spec(spec: dict) -> None:
            try:
                _render_segment(ffmpeg, **spec["kwargs"])
                os.replace(spec["tmp_path"], spec["cache_path"])
            except Exception:
                _remove_file_quietly(spec["tmp_path"])
                raise
            finally:
                gc.collect()

        if pending:
            _check_cancel()
            workers = min(_SEGMENT_WORKERS, len(pending))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_render_spec, spec) for spec in pending]
                for future in as_completed(futures):
                    future.result()
                    with _RENDER_LOCK:
                        _RENDER_STATE["completed_segments"] = min(
                            int(_RENDER_STATE.get("completed_segments") or 0) + 1,
                            int(_RENDER_STATE.get("total_segments") or 0),
                        )
                        _RENDER_STATE["updated_at"] = _now_iso()

        _check_cancel()
        _set_render_state(
            stage="concat",
            completed_segments=len(specs),
            total_segments=len(specs),
            message="",
        )

        # Strictly index-sorted (seg_0001 -> seg_NNNN) for the concat pass.
        segment_paths = [spec["cache_path"] for spec in specs]

        # Merged .mp3 audiobook: lightweight concat re-encode, no MoviePy load.
        audio_list = os.path.join(segments_dir, "_audio_concat.txt")
        with open(audio_list, "w", encoding="utf-8", newline="\n") as handle:
            for clip_path in (segment_paths if pacing_preset == "natural" else audio_paths):
                handle.write(_concat_entry(clip_path))
        _run_ffmpeg(
            ffmpeg,
            ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", audio_list,
             "-codec:a", "libmp3lame", "-qscale:a", "4", audio_path],
            "Merging audiobook MP3",
        )

        # Zero-reencode concatenation of all seg_*.mp4 clips.
        segments_list = os.path.join(segments_dir, "segments.txt")
        with open(segments_list, "w", encoding="utf-8", newline="\n") as handle:
            for segment_path in segment_paths:
                handle.write(_concat_entry(segment_path))

        bgm_path = None
        bgm_gain = _volume_gain(bgm_volume)
        if bgm_mood and str(bgm_mood).lower() != "none" and bgm_gain > 0:
            bgm_path = ensure_bgm_track(str(bgm_mood).lower())

        if bgm_path:
            mix_filter = (
                f"[0:a]volume=1.0[voice];"
                f"[1:a]volume={bgm_gain:.4f},atrim=0:{total_duration:.6f},asetpts=PTS-STARTPTS[bgm];"
                f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
            )
            _run_ffmpeg(
                ffmpeg,
                ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", segments_list,
                 "-stream_loop", "-1", "-i", str(bgm_path),
                 "-filter_complex", mix_filter,
                 "-map", "0:v:0", "-map", "[aout]",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                 video_path],
                "Concatenating segments with BGM",
            )
        else:
            _run_ffmpeg(
                ffmpeg,
                ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", segments_list,
                 "-c", "copy", video_path],
                "Concatenating segments",
            )

        _check_cancel()
        _set_render_state(stage="subtitles", message="")
        try:
            rendered_cues = []
            cue_offset = 0.0
            for spec in specs:
                rendered_cues.extend((cue_offset + start, cue_offset + end, phrase)
                                     for start, end, phrase in spec["kwargs"]["subtitle_cues"])
                cue_offset += spec["duration"]
            srt_path, vtt_path = write_subtitles(
                blocks, audio_results, video_dir, safe_name, mode=mode,
                include_silent_panels=include_silent_panels,
                editor_mode=editor_mode,
                silent_duration=silent_duration,
                tempo=tempo,
                width=size[0], font_path=font_path, font_size=font_size,
                cue_override=rendered_cues,
            )
            if os.path.abspath(mp3_dir) != os.path.abspath(video_dir):
                for source in (srt_path, vtt_path):
                    try:
                        shutil.copyfile(source, os.path.join(mp3_dir, os.path.basename(source)))
                    except OSError as exc:  # noqa: BLE001
                        logger.warning("Could not copy subtitle to audio dir: %s", exc)
        except OSError as exc:  # noqa: BLE001
            logger.warning("Could not write subtitle tracks: %s", exc)
            srt_path = vtt_path = None

        _set_render_state(
            active=False,
            stage="done",
            completed_segments=len(specs),
            total_segments=len(specs),
            video_path=video_path,
            message="",
            finished_at=_now_iso(),
        )
    except RenderCancelled:
        _set_render_state(
            active=False,
            stage="cancelled",
            cancelled=True,
            message="",
            finished_at=_now_iso(),
        )
        raise
    except Exception as exc:  # noqa: BLE001
        _set_render_state(
            active=False,
            stage="error",
            error=str(exc),
            message="",
            finished_at=_now_iso(),
        )
        raise
    finally:
        _RENDER_CANCEL.clear()
        shutil.rmtree(segments_dir, ignore_errors=True)
        gc.collect()

    return {
        "video_path": video_path,
        "audio_path": audio_path,
        "srt_path": srt_path,
        "vtt_path": vtt_path,
    }
