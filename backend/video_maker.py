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
import logging
import math
import os
import re
import shutil
import subprocess
import wave
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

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
) -> List[Tuple[float, float, str]]:
    """Build ``(start, end, text)`` cues timed to each rendered segment."""
    editor_mode = _normalize_editor_mode(editor_mode)
    silent_duration = _normalize_silent_duration(silent_duration)
    cues: List[Tuple[float, float, str]] = []
    cursor = 0.0
    for block, audio in _panel_sequence(
        blocks, audio_results, mode, include_silent_panels
    ):
        if audio is None:
            cursor += silent_duration
            continue
        duration = _item_duration(block, audio, silent_duration, editor_mode)
        text = (
            block.get("tamil_text")
            or audio.get("text")
            or block.get("original_text")
            or ""
        )
        text = " ".join(str(text).split())
        if text:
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
) -> Tuple[str, str]:
    """Write sentence-level ``.srt`` and ``.vtt`` tracks next to the exports."""
    os.makedirs(output_dir, exist_ok=True)
    cues = _subtitle_cues(
        blocks,
        audio_results,
        mode,
        include_silent_panels,
        editor_mode=editor_mode,
        silent_duration=silent_duration,
    )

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
    """Locate an FFmpeg binary (system PATH first, then imageio-ffmpeg)."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


_ENCODER_CACHE: dict = {}
_NVENC_DISABLED = False

_FFMPEG_CREATIONFLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
_FFMPEG_THREADS = ["-threads", "2"]
_LIBX264_PARAMS = ["-preset", "ultrafast", "-crf", "24"]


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
    """Run one FFmpeg pass, raising a RuntimeError with the stderr tail on failure."""
    proc = subprocess.run(
        [ffmpeg, *_FFMPEG_THREADS, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        creationflags=_FFMPEG_CREATIONFLAGS,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-2000:]
        raise RuntimeError(f"{description} failed: {tail or 'ffmpeg exited ' + str(proc.returncode)}")
    return proc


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
) -> None:
    """Render ONE dialogue line to ``segment_path`` with a direct FFmpeg pass.

    The still panel is zoompanned gently about ``focus`` (panning in from
    ``start_focus`` when consecutive lines share a panel), Tamil subtitles are
    burned in with ``drawtext``, and the line's audio is trimmed/padded to the
    exact frame duration so every segment concatenates with ``-c copy``.
    Temporary filter/subtitle files are removed and ``gc.collect()`` runs
    before returning, keeping peak memory at a single panel + clip.
    """
    width, height = size
    duration = frames / float(fps)
    lines, font_px, line_height = _subtitle_layout(subtitle_text, width, font_path, font_size)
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
        darken = ",eq=brightness=-0.18:saturation=0.85" if darken_cover else ""
        chains = [
            f"[0:v]scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2}{darken},"
            f"zoompan=z='{zoom_expr}':x='(iw-iw/zoom)*{fx_expr}':y='(ih-ih/zoom)*{fy_expr}'"
            f":d={frames}:s={width}x{height}:fps={fps},setsar=1,format=yuv420p[v0]"
        ]

        if lines:
            pad = int(font_px * 0.5)
            total_h = line_height * len(lines)
            if mode == "manhwa":
                start_y = max(0, height - total_h - pad * 2 - int(height * 0.04))
            else:
                start_y = max(0, (height - (total_h + pad * 2)) // 2)
            steps = []
            for line_no, txt_path in enumerate(text_files):
                y = start_y + pad + line_no * line_height
                steps.append(
                    # Bare filenames only: FFmpeg runs with cwd=segments_dir, so
                    # no drive colon/space path escaping is needed in the graph.
                    f"drawtext=fontfile={font_filter_name}"
                    f":textfile={os.path.basename(txt_path)}:fontsize={font_px}"
                    f":fontcolor={color_hex}:box=1:boxcolor=black@0.68:boxborderw={pad}"
                    f":x='(w-tw)/2':y={y}"
                )
            chains.append("[v0]" + ",".join(steps) + "[vout]")
        else:
            chains.append("[v0]null[vout]")

        chains.append(
            f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad,atrim=0:{duration:.6f},asetpts=PTS-STARTPTS[aout]"
        )
        # Passed inline (argv, no shell) so quoting stays safe on Windows;
        # -filter_complex_script was removed from newer FFmpeg CLI builds.
        filter_complex = ";".join(chains)

        def build_command(codec: str, params: List[str]) -> List[str]:
            return [
                "-y", "-loglevel", "error",
                "-i", str(image_path),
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
        except RuntimeError:
            if not used_nvenc:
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
    font_color: str = "white",
    bgm_mood: str = "none",
    bgm_volume: float = 12,
    output_dir: Optional[str] = None,
    audio_output_dir: Optional[str] = None,
    workspace_dir: Optional[str] = None,
    include_silent_panels: bool = True,
    editor_mode: str = "auto",
    silent_duration: float = SILENT_PANEL_SECONDS,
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

    Returns:
        ``{"video_path": ..., "audio_path": ..., "srt_path": ..., "vtt_path": ...}``.
    """
    if mode not in ("manhwa", "book"):
        raise ValueError(f"Unsupported mode: {mode}")
    if aspect_ratio not in ASPECT_SIZES:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    if not audio_results:
        raise ValueError("No audio results to render")
    fps = int(fps) if int(fps) > 0 else 24
    zoom = max(0.0, float(zoom))
    editor_mode = _normalize_editor_mode(editor_mode)
    silent_duration = _normalize_silent_duration(silent_duration)

    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found on PATH or via imageio-ffmpeg")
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

    size = ASPECT_SIZES[aspect_ratio]
    font_path = _find_tamil_font()
    safe_name = "".join(c for c in output_name if c.isalnum() or c in ("-", "_")) or "output"
    video_path = os.path.join(video_dir, f"{safe_name}.mp4")
    audio_path = os.path.join(mp3_dir, f"{safe_name}.mp3")
    srt_path = vtt_path = None
    fallback_bg = _make_fallback_background(os.path.join(segments_dir, "_fallback_bg.png"))
    # Copy the Tamil font next to the segments so drawtext can reference a
    # bare filename (avoids Windows drive-colon/space escaping in filtergraphs).
    font_filter_name = "_font.ttf"
    shutil.copyfile(font_path, os.path.join(segments_dir, font_filter_name))

    segment_paths: List[str] = []
    audio_paths: List[str] = []
    total_duration = 0.0
    try:
        silent_wav = _write_silent_wav(os.path.join(segments_dir, "_silence.wav"))
        items = _panel_sequence(blocks, audio_results, mode, include_silent_panels)
        previous_image: Optional[str] = None
        previous_panel: Optional[int] = None
        previous_focus: Optional[Tuple[float, float]] = None
        for index, (block, audio) in enumerate(items, start=1):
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
                )
                text = (
                    block.get("tamil_text")
                    or audio.get("text")
                    or block.get("original_text", "")
                )
                segment_audio = str(audio_file)
            else:
                # Panel without dialogue (or silent placeholder): hold for the
                # configured silent beat with silent audio and subtle motion.
                duration = silent_duration
                text = ""
                segment_audio = silent_wav

            frames = max(1, math.ceil(duration * fps - 1e-9))

            darken_cover = False
            segment_zoom = zoom
            panel_index: Optional[int] = None
            preset = "bubble"
            if mode == "manhwa":
                raw_image = block.get("image_path")
                if not raw_image or not os.path.isfile(str(raw_image)):
                    raise ValueError(
                        f"Panel image missing for block {block.get('id')}: {raw_image!r}"
                    )
                image_path = str(raw_image)
                panel_index = _as_panel_index(block)
                if editor_mode == "manual":
                    candidate = str(block.get("zoom_preset") or "").strip().lower()
                    if candidate in ZOOM_PRESETS:
                        preset = candidate
                bubble_focus = _block_focus(block) or (0.5, 0.5)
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
                else:
                    start_focus = focus
            else:
                if cover_image and os.path.isfile(str(cover_image)):
                    image_path = str(cover_image)
                    darken_cover = True
                else:
                    image_path = fallback_bg
                focus = start_focus = (0.5, 0.5)

            segment_path = os.path.join(segments_dir, f"seg_{index:04d}.mp4")
            logger.info(
                "Rendering segment %d/%d (%s %s, %.2fs, preset=%s)",
                index,
                len(items),
                mode,
                "dialogue" if is_voiced else "silent",
                frames / fps,
                preset,
            )
            _render_segment(
                ffmpeg,
                image_path=str(image_path),
                darken_cover=darken_cover,
                audio_path=segment_audio,
                segment_path=segment_path,
                segments_dir=segments_dir,
                index=index,
                frames=frames,
                fps=fps,
                size=size,
                font_path=font_path,
                font_filter_name=font_filter_name,
                subtitle_text=str(text or ""),
                font_size=font_size,
                font_color=font_color,
                mode=mode,
                zoom=segment_zoom,
                focus=focus,
                start_focus=start_focus,
            )
            segment_paths.append(segment_path)
            audio_paths.append(segment_audio)
            total_duration += frames / fps
            if mode == "manhwa":
                previous_image = image_path
                previous_panel = panel_index
                previous_focus = focus if is_voiced else None
            del block, audio, audio_file, image_path, segment_path
            gc.collect()

        # Merged .mp3 audiobook: lightweight concat re-encode, no MoviePy load.
        audio_list = os.path.join(segments_dir, "_audio_concat.txt")
        with open(audio_list, "w", encoding="utf-8", newline="\n") as handle:
            for clip_path in audio_paths:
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

        try:
            srt_path, vtt_path = write_subtitles(
                blocks, audio_results, video_dir, safe_name, mode=mode,
                include_silent_panels=include_silent_panels,
                editor_mode=editor_mode,
                silent_duration=silent_duration,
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
    finally:
        shutil.rmtree(segments_dir, ignore_errors=True)
        gc.collect()

    return {
        "video_path": video_path,
        "audio_path": audio_path,
        "srt_path": srt_path,
        "vtt_path": vtt_path,
    }
