"""Video and audiobook rendering with MoviePy + FFmpeg.

Two modes are supported:

* **Manhwa mode** – each panel is shown for the length of its Tamil audio,
  with a gentle Ken Burns zoom that pans to the active speech bubble and
  burned-in Tamil subtitles at the bottom.
* **Book mode** – a dark gradient (or an optional cover image) with centered
  Tamil subtitles synced to each audio chunk.

Both produce a final ``.mp4`` (9:16, 16:9 or 1:1) plus a merged ``.mp3``
audiobook inside ``output/``, together with sentence-level ``.srt`` and ``.vtt``
subtitle tracks. Subtitles are rendered with Pillow using a Tamil Unicode font
so glyphs never fall back to boxes. H.264 encoding prefers ``h264_nvenc`` when
the system FFmpeg exposes it (and CUDA is usable), otherwise ``libx264`` with a
fast preset is used.
"""

from __future__ import annotations

import glob
import logging
import math
import os
import shutil
import subprocess
import wave
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import moviepy

_MOVIEPY_V2 = str(getattr(moviepy, "__version__", "1")).startswith("2")
if _MOVIEPY_V2:
    from moviepy import (  # type: ignore
        AudioArrayClip,
        AudioFileClip,
        CompositeAudioClip,
        VideoClip,
        concatenate_audioclips,
        concatenate_videoclips,
    )
else:
    from moviepy.audio.AudioClip import AudioArrayClip  # type: ignore
    from moviepy.editor import (  # type: ignore
        AudioFileClip,
        CompositeAudioClip,
        VideoClip,
        concatenate_audioclips,
        concatenate_videoclips,
    )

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
BGM_SAMPLE_RATE = 44100
BGM_SECONDS = 8.0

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


def _load_background(image_path: Optional[str], width: int, height: int, darken: float = 0.0) -> Image.Image:
    if image_path and os.path.exists(image_path):
        try:
            img = Image.open(image_path).convert("RGB")
            if darken > 0:
                img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), darken)
            return img
        except OSError:
            pass
    return _dark_gradient(width, height)


def _prepare_background(base: Image.Image, width: int, height: int, zoom: float) -> Image.Image:
    bw, bh = base.size
    cover = max(width / bw, height / bh)
    scale = cover * (1 + max(zoom, 0.0))
    nw = max(1, int(bw * scale) + 1)
    nh = max(1, int(bh * scale) + 1)
    if (nw, nh) == (bw, bh):
        return base
    return base.resize((nw, nh), Image.LANCZOS)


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


def _crop_zoom(
    prepared: Image.Image,
    t: float,
    duration: float,
    width: int,
    height: int,
    zoom: float,
    focus: Optional[Tuple[float, float]] = None,
    start_focus: Optional[Tuple[float, float]] = None,
) -> Image.Image:
    """Crop and zoom, optionally panning the focus from ``start_focus``."""
    progress = 0.0 if duration <= 0 else min(max(t / duration, 0.0), 1.0)
    if zoom <= 0:
        factor = 1.0
    else:
        factor = (1 + zoom) / (1 + zoom * progress)
    cw = width * factor
    ch = height * factor

    target = focus or (0.5, 0.5)
    origin = start_focus or target
    if duration <= 0:
        eased = 1.0
    else:
        eased = progress * progress * (3.0 - 2.0 * progress)
    focus_x = origin[0] + (target[0] - origin[0]) * eased
    focus_y = origin[1] + (target[1] - origin[1]) * eased

    max_left = max(0.0, prepared.width - cw)
    max_top = max(0.0, prepared.height - ch)
    left = min(max(focus_x * prepared.width - cw / 2.0, 0.0), max_left)
    top = min(max(focus_y * prepared.height - ch / 2.0, 0.0), max_top)

    crop = prepared.crop((left, top, left + cw, top + ch))
    return crop.resize((width, height), Image.LANCZOS)


def _build_clip(
    block: dict,
    audio: dict,
    mode: str,
    size: Tuple[int, int],
    font_path: Optional[str],
    fps: int,
    zoom: float,
    cover_image: Optional[str],
    font_size: str = "medium",
    font_color: str = "white",
    focus: Optional[Tuple[float, float]] = None,
    start_focus: Optional[Tuple[float, float]] = None,
):
    width, height = size
    duration = float(audio.get("duration", 1.0)) or 1.0
    text = block.get("tamil_text") or audio.get("text") or block.get("original_text", "")

    if mode == "manhwa":
        base = _load_background(block.get("image_path"), width, height)
        base_zoom = zoom
        if focus is None:
            focus = _block_focus(block)
        bottom_margin = int(height * 0.04)
    else:
        if cover_image:
            base = _load_background(cover_image, width, height, darken=0.45)
            base_zoom = zoom * 0.5
        else:
            base = _dark_gradient(width, height)
            base_zoom = 0.0
        focus = None
        start_focus = None
        bottom_margin = None

    prepared = _prepare_background(base, width, height, base_zoom)
    subtitle = _render_subtitle(text, int(width * 0.86), font_path, font_size, font_color)

    sub_x = max(0, (width - subtitle.width) // 2)
    if bottom_margin is None:
        sub_y = max(0, (height - subtitle.height) // 2)
    else:
        sub_y = max(0, height - subtitle.height - bottom_margin)

    def make_frame(t: float) -> np.ndarray:
        frame = _crop_zoom(
            prepared,
            t,
            duration,
            width,
            height,
            base_zoom,
            focus=focus,
            start_focus=start_focus,
        ).convert("RGBA")
        frame.alpha_composite(subtitle, (sub_x, sub_y))
        return np.array(frame.convert("RGB"))

    clip = VideoClip(make_frame, duration=duration)
    clip.fps = fps
    return clip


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


def _build_bgm_clip(mood: Optional[str], volume: float, duration: float):
    """Load, loop and attenuate the chosen BGM track for ``duration`` seconds."""
    if not mood or mood == "none":
        return None
    gain = _volume_gain(volume)
    if gain <= 0:
        return None
    path = ensure_bgm_track(mood)
    if not path:
        return None
    try:
        source = AudioFileClip(path)
        samples = source.to_soundarray(fps=BGM_SAMPLE_RATE)
        source.close()
    except Exception:  # noqa: BLE001 - bad/unsupported audio file
        return None

    if samples.ndim == 1:
        samples = np.column_stack([samples, samples])
    elif samples.shape[1] == 1:
        samples = np.repeat(samples, 2, axis=1)

    want = max(1, int(duration * BGM_SAMPLE_RATE))
    repeats = int(np.ceil(want / max(len(samples), 1)))
    samples = np.tile(samples, (repeats, 1))[:want]
    return AudioArrayClip((samples * gain).astype(np.float32), fps=BGM_SAMPLE_RATE)


def _set_audio(clip, audio):
    if _MOVIEPY_V2:
        return clip.with_audio(audio)
    return clip.set_audio(audio)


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


def _subtitle_cues(blocks: List[dict], audio_results: List[dict]) -> List[Tuple[float, float, str]]:
    """Build ``(start, end, text)`` cues timed to each audio chunk, in order."""
    block_by_id = {block.get("id"): block for block in blocks}
    cues: List[Tuple[float, float, str]] = []
    cursor = 0.0
    for audio in audio_results:
        try:
            duration = float(audio.get("duration") or 1.0)
        except (TypeError, ValueError):
            duration = 1.0
        duration = max(duration, 0.01)
        block = block_by_id.get(audio.get("id"), {})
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
) -> Tuple[str, str]:
    """Write sentence-level ``.srt`` and ``.vtt`` tracks next to the exports."""
    os.makedirs(output_dir, exist_ok=True)
    cues = _subtitle_cues(blocks, audio_results)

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
                [ffmpeg, "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                timeout=20,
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
    return ("libx264", ["-preset", "fast", "-crf", "23"], False)


def _write_video_file(final, video_path: str, fps: int) -> None:
    """Encode the MP4, falling back to libx264 if NVENC fails at runtime."""
    codec, params, used_nvenc = _video_codec_params()
    try:
        final.write_videofile(
            video_path,
            fps=fps,
            codec=codec,
            audio_codec="aac",
            ffmpeg_params=params,
        )
    except Exception:  # noqa: BLE001
        if not used_nvenc:
            raise
        global _NVENC_DISABLED
        _NVENC_DISABLED = True
        logger.warning("h264_nvenc encoding failed; retrying with libx264", exc_info=True)
        final.write_videofile(
            video_path,
            fps=fps,
            codec="libx264",
            audio_codec="aac",
            ffmpeg_params=["-preset", "fast", "-crf", "23"],
        )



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
) -> dict:
    """Render a video and merged audiobook.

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
        zoom: Zoom-in strength for panelled/clip backgrounds. In manhwa mode
            the crop also pans toward each block's bubble center.
        font_size: ``"small"``, ``"medium"`` or ``"large"`` subtitle size.
        font_color: ``"white"``, ``"yellow"``, ``"cyan"`` or a hex color.
        bgm_mood: ``"none"``, ``"calm"``, ``"action"`` or ``"suspense"``.
        bgm_volume: Background music level. 0-30 (%) or 0-1.
        output_dir: Optional folder for the MP4. Defaults to ``output/``.
        audio_output_dir: Optional folder for the merged MP3. Defaults to
            ``output_dir``.

    Returns:
        ``{"video_path": ..., "audio_path": ..., "srt_path": ..., "vtt_path": ...}``.
    """
    if mode not in ("manhwa", "book"):
        raise ValueError(f"Unsupported mode: {mode}")
    if aspect_ratio not in ASPECT_SIZES:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    if not audio_results:
        raise ValueError("No audio results to render")

    video_dir = output_dir or OUTPUT_DIR
    mp3_dir = audio_output_dir or video_dir
    os.makedirs(video_dir, exist_ok=True)
    os.makedirs(mp3_dir, exist_ok=True)
    size = ASPECT_SIZES[aspect_ratio]
    font_path = _find_tamil_font()
    block_by_id = {block.get("id"): block for block in blocks}

    audio_clips = [AudioFileClip(audio["audio_path"]) for audio in audio_results]
    try:
        merged_audio = concatenate_audioclips(audio_clips)
    except IndexError:
        merged_audio = audio_clips[0]

    video_clips = []
    previous_image: Optional[str] = None
    previous_focus: Optional[Tuple[float, float]] = None
    for audio in audio_results:
        block = block_by_id.get(audio.get("id"), {})
        focus = _block_focus(block) if mode == "manhwa" else None
        start_focus = (
            previous_focus
            if focus is not None and previous_image == block.get("image_path")
            else None
        )
        video_clips.append(
            _build_clip(
                block, audio, mode, size, font_path, fps, zoom, cover_image,
                font_size, font_color,
                focus=focus,
                start_focus=start_focus,
            )
        )
        if focus is not None:
            previous_focus = focus
            previous_image = block.get("image_path")

    final = concatenate_videoclips(video_clips, method="chain")
    final = _set_audio(final, merged_audio)

    bgm_clip = _build_bgm_clip(bgm_mood, bgm_volume, float(final.duration or merged_audio.duration))
    if bgm_clip is not None:
        final = _set_audio(final, CompositeAudioClip([merged_audio, bgm_clip]))

    safe_name = "".join(c for c in output_name if c.isalnum() or c in ("-", "_")) or "output"
    video_path = os.path.join(video_dir, f"{safe_name}.mp4")
    audio_path = os.path.join(mp3_dir, f"{safe_name}.mp3")

    merged_audio.write_audiofile(audio_path)
    _write_video_file(final, video_path, fps)

    try:
        srt_path, vtt_path = write_subtitles(
            blocks, audio_results, video_dir, safe_name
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

    final.close()
    for clip in video_clips:
        clip.close()
    if bgm_clip is not None:
        bgm_clip.close()
    merged_audio.close()
    for clip in audio_clips:
        clip.close()

    return {
        "video_path": video_path,
        "audio_path": audio_path,
        "srt_path": srt_path,
        "vtt_path": vtt_path,
    }
