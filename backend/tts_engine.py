"""Multi-voice Tamil text-to-speech using edge-tts with an offline fallback.

Synthesises each dialogue line into an individual ``.mp3`` under
``output/audio/`` and reports the exact audio duration (via MoviePy, which
uses system ffmpeg). Every edge-tts result is validated against real MPEG/ID3
headers before use, so truncated or WAV-in-``.mp3`` files never reach FFmpeg.
If edge-tts cannot reach the network, Windows SAPI (via ``pyttsx3``) renders a
``.wav`` first and converts it to MP3 with FFmpeg; if conversion fails the WAV
path is returned so playback still works without a container mismatch.
"""

from __future__ import annotations

import asyncio
import gc
import hashlib
import json
import logging
import os
import re
import shutil
import struct
import subprocess
import threading
from file_lock import locked
import time
import wave
from pathlib import Path
from typing import Callable, List, Optional

import edge_tts

import resource_manager

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(_PROJECT_ROOT, "output", "audio")

# edge-tts drops WebSocket responses (NoAudioReceived) when too many
# connections open at once, so cap concurrency and retry transient failures.
EDGE_MAX_CONCURRENCY = 2
EDGE_MAX_ATTEMPTS = 3
EDGE_BACKOFF_SECONDS = (0.5, 1.5)
TTS_CACHE_FILENAME = "tts_cache.json"
# Per-line cache updates are appended to a journal so a checkpoint after every
# line stays O(1) instead of rewriting (and re-parsing) the whole cache file.
TTS_CACHE_JOURNAL = "tts_cache.journal.jsonl"
TTS_CACHE_COMPACT_BYTES = 256 * 1024
TTS_CACHE_VERSION = 2
_TTS_CACHE_LOCK = threading.Lock()


def _edge_concurrency() -> int:
    if resource_manager.resource_manager.low_memory_enabled():
        return 1
    return max(1, int(EDGE_MAX_CONCURRENCY))
# A single edge-tts line must never hang forever on a stalled websocket; cap
# each download so one dropped connection cannot freeze the whole render.
EDGE_TIMEOUT_SECONDS = 15.0

# Experimental zero-shot voice cloning. IndicF5 is heavy for a 4 GB RTX 2050,
# so we only try it when enough VRAM is free and otherwise use edge-tts.
INDICF5_MODEL_NAME = "ai4bharat/IndicF5"
INDICF5_MIN_VRAM_GB = 3.0
INDICF5_SAMPLE_RATE = 24000

# Lightweight offline Tamil TTS (~140 MB) used automatically when edge-tts has
# no network access, before falling back to Windows SAPI.
MMS_MODEL_NAME = "facebook/mms-tts-tam"
MMS_SAMPLE_RATE = 16000
MMS_MIN_VRAM_GB = 0.6

TTS_ENGINES = ("edge-tts", "indicf5", "mms-tamil", "verba-tts")

# Optional experimental Verba TTS provider. Empty endpoint => always edge-tts.
VERBA_TTS_ENDPOINT_ENV = "VERBA_TTS_ENDPOINT"
VERBA_TTS_MALE_VOICE_ENV = "VERBA_TTS_MALE_VOICE"
VERBA_TTS_FEMALE_VOICE_ENV = "VERBA_TTS_FEMALE_VOICE"
VERBA_TTS_TIMEOUT = 15.0
VERBA_TTS_DEFAULT_MALE_VOICE = "male"
VERBA_TTS_DEFAULT_FEMALE_VOICE = "female"

# Target loudness for every generated line so edge-tts, IndicF5 and the offline
# fallback sit at a consistent level under background music (EBU R128).
LOUDNORM_FILTER = "loudnorm=I=-16:TP=-1.5:LRA=11"

_INDICF5_LOCK = threading.Lock()
_INDICF5_CACHE: dict = {"model": None, "failed": False, "reason": ""}

_MMS_LOCK = threading.Lock()
_MMS_CACHE: dict = {
    "model": None,
    "tokenizer": None,
    "device": "cpu",
    "failed": False,
    "reason": "",
}

VOICE_PRESETS = {
    "Male": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "+2Hz",
        "rate": "+0%",
        "volume": "+0%",
        "gender": "male",
    },
    "Deep Male": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "-10Hz",
        "rate": "-6%",
        "volume": "+0%",
        "gender": "male",
    },
    "Female": {
        "voice": "ta-IN-PallaviNeural",
        "pitch": "+4Hz",
        "rate": "+2%",
        "volume": "+0%",
        "gender": "female",
    },
    "Narrator": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "-3Hz",
        "rate": "-2%",
        "volume": "+0%",
        "gender": "male",
    },
}

# Speaker/character names that should always resolve to a female voice even when
# the block does not carry an explicit ``gender`` field.
_FEMALE_NAME_HINTS = {
    "chloe",
    "chloé",
    "heroine",
    "girl",
    "woman",
    "lady",
    "queen",
    "princess",
    "mother",
    "sister",
    "wife",
    "female",
}
_MALE_NAME_HINTS = {
    "hero",
    "boy",
    "man",
    "sir",
    "king",
    "prince",
    "father",
    "brother",
    "husband",
    "male",
    "narrator",
}

EMOTION_PROFILES = {
    "Neutral": {"pitch": 0, "rate": 0, "volume": 0},
    # The current engines expose pitch/rate/volume, not reliable style tokens.
    # Keep these adjustments small; loudnorm controls the final level.
    "Calm": {"pitch": -2, "rate": -5, "volume": 0},
    "Angry": {"pitch": 3, "rate": 6, "volume": 5},
    "Sad": {"pitch": -3, "rate": -7, "volume": -3},
    "Happy": {"pitch": 3, "rate": 6, "volume": 3},
    "Teasing": {"pitch": 2, "rate": -3, "volume": 0},
    "Whisper": {"pitch": -2, "rate": -6, "volume": -12},
    "Excited": {"pitch": 4, "rate": 7, "volume": 4},
    "Question": {"pitch": 4, "rate": 2, "volume": 0},
}

_EMOTION_LOOKUP = {
    name.lower(): name for name in EMOTION_PROFILES
}
_PROSODY_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)")

# Real MP3 files start with an MPEG frame sync word or an ID3 tag. edge-tts can
# leave a truncated/empty file behind on dropped WebSocket frames, so validate
# the header and size before letting FFmpeg/MoviePy touch it.
_MIN_MP3_BYTES = 512
_MP3_HEADERS = (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"ID3")
_MIN_WAV_BYTES = 44
# Any Unicode letter or digit counts as pronounceable; symbols/emoji alone do not.
_PRONOUNCEABLE_RE = re.compile(r"[^\W_]", re.UNICODE)
# Failed translations are never voiced as a placeholder sentence.
_PLACEHOLDER_TRANSLATIONS = {"மொழிபெயர்ப்பு கிடைக்கவில்லை"}


def _is_valid_mp3(path: str) -> bool:
    """Return ``True`` only for a non-trivial file with a real MPEG/ID3 header."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= _MIN_MP3_BYTES:
            return False
        with open(path, "rb") as handle:
            header = handle.read(3)
    except OSError:
        return False
    return any(header.startswith(signature) for signature in _MP3_HEADERS)


def _is_valid_wav(path: str) -> bool:
    """Return ``True`` only for a real RIFF/WAVE file with audio data."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= _MIN_WAV_BYTES:
            return False
        with open(path, "rb") as handle:
            header = handle.read(12)
    except OSError:
        return False
    return header[:4] == b"RIFF" and header[8:12] == b"WAVE"


def _is_valid_audio_file(path: Optional[str]) -> bool:
    """Return ``True`` for an existing, valid ``.mp3``/``.wav`` clip on disk."""
    text = str(path or "").strip()
    if not text or not os.path.isfile(text):
        return False
    suffix = os.path.splitext(text)[1].lower()
    if suffix == ".mp3":
        return _is_valid_mp3(text)
    if suffix == ".wav":
        return _is_valid_wav(text)
    return False


def _has_pronounceable_text(text: str) -> bool:
    """Return ``False`` for empty or punctuation/symbol-only strings."""
    return bool(_PRONOUNCEABLE_RE.search(str(text or "")))


def _normalize_emotion(value: Optional[str]) -> str:
    return _EMOTION_LOOKUP.get(str(value or "").strip().lower(), "Neutral")


def _parse_prosody(value: Optional[str]) -> float:
    match = _PROSODY_RE.match(str(value or "0"))
    if not match:
        return 0.0
    try:
        return float(match.group(1))
    except (TypeError, ValueError):
        return 0.0


def _format_prosody(value: float, unit: str) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):+d}{unit}"
    return f"{value:+g}{unit}"


def _add_prosody(value: Optional[str], delta: float, unit: str) -> str:
    return _format_prosody(_parse_prosody(value) + delta, unit)


def _normalize_gender(value: Optional[str]) -> Optional[str]:
    """Map common gender spellings to ``"male"``/``"female"`` (or ``None``)."""
    key = str(value or "").strip().lower()
    if not key:
        return None
    if key in ("female", "f", "woman", "girl", "lady", "womanly"):
        return "female"
    if key in ("male", "m", "man", "boy", "gentleman", "masculine"):
        return "male"
    if "female" in key or "woman" in key or "girl" in key:
        return "female"
    if "male" in key or "man" in key or "boy" in key:
        return "male"
    return None


def _name_gender_hint(name: str) -> Optional[str]:
    """Return a gender hint from a speaker/character name, or ``None``."""
    text = str(name or "").strip().lower()
    if not text:
        return None
    if any(hint in text for hint in _FEMALE_NAME_HINTS):
        return "female"
    if any(hint in text for hint in _MALE_NAME_HINTS):
        return "male"
    return None


def _resolve_gender(speaker: str, block: dict) -> str:
    """Resolve a block's gender, preferring explicit fields over name guesses.

    Explicit ``gender`` always wins so a line tagged female can never be
    silently downgraded to the male preset by a missing/custom speaker name.
    """
    for key in ("gender", "voice_gender", "character_gender"):
        gender = _normalize_gender(block.get(key))
        if gender:
            return gender

    speaker_text = str(speaker or "").strip()
    preset_gender = _normalize_gender(
        (VOICE_PRESETS.get(speaker_text) or {}).get("gender")
    )
    if preset_gender:
        return preset_gender

    for key in ("character_name", "character", "name"):
        value = block.get(key)
        if isinstance(value, dict):
            value = value.get("name")
        gender = _name_gender_hint(value) or _normalize_gender(value)
        if gender:
            return gender

    gender = _name_gender_hint(speaker_text) or _normalize_gender(speaker_text)
    if gender:
        return gender
    return "male"


def _preset_name_for_gender(speaker: str, gender: str) -> str:
    """Pick the closest preset name while enforcing the resolved gender."""
    speaker_text = str(speaker or "").strip()
    if gender == "female":
        return "Female"
    if speaker_text == "Deep Male":
        return "Deep Male"
    if speaker_text == "Narrator" or not speaker_text:
        return "Narrator"
    return "Male"


def _resolve_preset(
    speaker: str,
    block: dict,
    emotion_override: Optional[str] = None,
) -> dict:
    """Combine a gender-matched speaker preset with emotion/manual overrides."""
    gender = _resolve_gender(speaker, block)
    preset = dict(VOICE_PRESETS[_preset_name_for_gender(speaker, gender)])
    preset.setdefault("volume", "+0%")
    preset["gender"] = gender

    emotion_value = (
        emotion_override
        if str(emotion_override or "").strip()
        else block.get("emotion")
    )
    emotion = _normalize_emotion(emotion_value)
    profile = EMOTION_PROFILES[emotion]
    preset["pitch"] = _add_prosody(preset.get("pitch"), profile["pitch"], "Hz")
    preset["rate"] = _add_prosody(preset.get("rate"), profile["rate"], "%")
    preset["volume"] = _add_prosody(
        preset.get("volume"), profile["volume"], "%"
    )
    preset["emotion"] = emotion

    for key in ("voice", "pitch", "rate", "volume"):
        if block.get(key):
            preset[key] = block[key]
    return preset


def _wav_declares_bad_size(path: Path) -> bool:
    """Return ``True`` when the RIFF ``data`` chunk size is missing/invalid.

    Windows SAPI commonly writes ``0xFFFFFFFF`` for the data-chunk size, which
    makes readers report ``Duration: N/A`` and makes FFmpeg emit ``Ignoring
    maximum wav data size`` warnings. Such headers cannot be trusted.
    """
    try:
        with open(path, "rb") as handle:
            header = handle.read(12)
            if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return True
            while True:
                chunk_id = handle.read(4)
                if len(chunk_id) < 4:
                    return False
                size_bytes = handle.read(4)
                if len(size_bytes) < 4:
                    return False
                (chunk_size,) = struct.unpack("<I", size_bytes)
                if chunk_id == b"data":
                    return chunk_size in (0, 0xFFFFFFFF)
                if chunk_size == 0xFFFFFFFF:
                    return True
                handle.seek(chunk_size + (chunk_size & 1), os.SEEK_CUR)
    except OSError:
        return True


def _wav_duration(path: Path) -> float:
    """Return WAV duration via the stdlib ``wave`` module, with byte fallback."""
    if not _wav_declares_bad_size(path):
        try:
            with wave.open(str(path), "rb") as wav:
                framerate = wav.getframerate()
                frames = wav.getnframes()
                if framerate > 0 and frames > 0:
                    return round(frames / float(framerate), 3)
        except Exception:  # noqa: BLE001 - malformed header, use byte math
            pass
    try:
        size = path.stat().st_size
    except OSError:
        return 0.0
    # SAPI WAVs are typically 22050 Hz / 16-bit / mono => 44100 bytes per second.
    return round(max(0.5, (size - 44) / 44100.0), 3)


def _mp3_duration(path: Path) -> float:
    """Return MP3 duration via ``mutagen``, then ffprobe, then MoviePy.

    Every external probe is bounded by a timeout so a corrupt or locked file
    can never freeze the post-synthesis handoff.
    """
    try:
        from mutagen.mp3 import MP3

        return round(float(MP3(str(path)).info.length), 3)
    except Exception:  # noqa: BLE001 - mutagen missing or unreadable
        pass

    ffprobe = _find_ffprobe()
    if ffprobe:
        command = [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]
        try:
            proc = subprocess.run(
                command, capture_output=True, timeout=15, text=True
            )
            value = (proc.stdout or "").strip()
            if proc.returncode == 0 and value:
                return round(float(value), 3)
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            logger.warning("ffprobe duration probe failed for %s (%s)", path, exc)

    try:
        from moviepy.editor import AudioFileClip
    except ImportError:  # pragma: no cover - older moviepy layout
        from moviepy.audio.io.AudioFileClip import AudioFileClip

    clip = AudioFileClip(str(path))
    try:
        return round(float(clip.duration), 3)
    finally:
        clip.close()


def _get_audio_duration(path: Path) -> float:
    """Return the exact duration of ``path`` in seconds.

    WAV files are measured with the stdlib ``wave`` module (falling back to
    byte math for broken SAPI headers), MP3 files with ``mutagen`` (falling back
    to MoviePy). FFmpeg is never invoked as a bare ``ffmpeg -i`` probe.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".wav":
        return _wav_duration(path)
    if suffix == ".mp3":
        return _mp3_duration(path)
    try:
        from moviepy.editor import AudioFileClip
    except ImportError:  # pragma: no cover - older moviepy layout
        from moviepy.audio.io.AudioFileClip import AudioFileClip

    clip = AudioFileClip(str(path))
    try:
        return round(float(clip.duration), 3)
    finally:
        clip.close()


def _repair_wav_header(path: Path) -> None:
    """Rewrite RIFF/data chunk sizes so FFmpeg and MoviePy read exact length.

    SAPI occasionally leaves the declared sizes at ``0xFFFFFFFF``. This patches
    both the top-level RIFF size and the ``data`` chunk size to the real file
    size, which removes ``Ignoring maximum wav data size`` warnings.
    """
    try:
        total = path.stat().st_size
        with open(path, "r+b") as handle:
            header = handle.read(12)
            if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return

            handle.seek(4)
            handle.write(struct.pack("<I", max(0, total - 8)))

            handle.seek(12)
            while True:
                chunk_id = handle.read(4)
                if len(chunk_id) < 4:
                    return
                size_bytes = handle.read(4)
                if len(size_bytes) < 4:
                    return
                (chunk_size,) = struct.unpack("<I", size_bytes)
                if chunk_id == b"data":
                    available = max(0, total - handle.tell())
                    if chunk_size != available:
                        handle.seek(-4, os.SEEK_CUR)
                        handle.write(struct.pack("<I", available))
                    return
                if chunk_size == 0xFFFFFFFF:
                    return
                handle.seek(chunk_size + (chunk_size & 1), os.SEEK_CUR)
    except OSError:
        pass


async def _synthesize(
    text: str,
    out_path: str,
    voice: str,
    pitch: str,
    rate: str,
    volume: str = "+0%",
) -> None:
    communicate = edge_tts.Communicate(
        text, voice, rate=rate, pitch=pitch, volume=volume
    )
    try:
        await asyncio.wait_for(
            communicate.save(out_path), timeout=EDGE_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError as exc:
        raise TimeoutError(
            f"edge-tts timed out after {EDGE_TIMEOUT_SECONDS:.0f}s"
        ) from exc


def _find_ffmpeg() -> Optional[str]:
    """Return FFmpeg from PATH, installed WinGet build, or imageio bundle."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    if os.name == "nt":
        import glob

        winget_root = os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*",
        )
        for package_dir in sorted(glob.glob(winget_root)):
            matches = glob.glob(os.path.join(package_dir, "*", "bin", "ffmpeg.exe"))
            if matches and os.path.isfile(matches[0]):
                return matches[0]
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def _find_ffprobe() -> Optional[str]:
    """Return a usable ffprobe executable, or ``None`` when unavailable."""
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ffmpeg = _find_ffmpeg()
    if ffmpeg:
        folder = os.path.dirname(ffmpeg)
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = os.path.join(folder, name)
            if os.path.isfile(candidate):
                return candidate
    if os.name == "nt":
        import glob

        winget_root = os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*",
        )
        for package_dir in sorted(glob.glob(winget_root)):
            matches = glob.glob(os.path.join(package_dir, "*", "bin", "ffprobe.exe"))
            if matches and os.path.isfile(matches[0]):
                return matches[0]
    return None


def _convert_wav_to_mp3(wav_path: str, out_path: str) -> str:
    """Transcode ``wav_path`` to ``out_path``; return the MP3 or WAV fallback."""
    _repair_wav_header(Path(wav_path))
    ffmpeg = _find_ffmpeg()
    if ffmpeg and out_path.lower().endswith(".mp3"):
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-fflags",
                    "+genpts",
                    "-i",
                    wav_path,
                    "-codec:a",
                    "libmp3lame",
                    "-qscale:a",
                    "4",
                    out_path,
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
            if _is_valid_mp3(out_path):
                _remove_file(wav_path)
                return out_path
            _remove_file(out_path)
            logger.warning("FFmpeg produced an invalid MP3; using the WAV file")
        except Exception as exc:  # noqa: BLE001
            _remove_file(out_path)
            logger.warning("FFmpeg MP3 conversion failed (%s); using WAV", exc)
    return wav_path


def _normalize_loudness(path: str) -> str:
    """Normalize a generated clip to a consistent loudness with FFmpeg.

    Applies EBU R128 ``loudnorm`` so every engine (edge-tts, IndicF5, offline
    SAPI) plays back at the same perceived level. Returns the original path
    unchanged if FFmpeg is missing or the file is not an ``.mp3``/``.wav``.
    """
    if not path or not os.path.isfile(path):
        return path
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".mp3", ".wav"):
        return path
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        return path
    tmp_path = os.path.splitext(path)[0] + f".norm{ext}"
    try:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-fflags",
                "+genpts",
                "-i",
                path,
                "-af",
                LOUDNORM_FILTER,
                tmp_path,
            ],
            check=True,
            capture_output=True,
            timeout=15,
        )
        if os.path.getsize(tmp_path) > 0:
            os.replace(tmp_path, path)
        else:
            _remove_file(tmp_path)
    except Exception as exc:  # noqa: BLE001
        _remove_file(tmp_path)
        logger.warning("Loudness normalization failed for %s (%s)", path, exc)
    return path


def _indicf5_available() -> bool:
    """Return ``True`` when an IndicF5 implementation can be imported."""
    try:
        import indicf5  # noqa: F401
    except Exception:  # noqa: BLE001
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except Exception:  # noqa: BLE001
            return False
    return True


def _release_indicf5(_handle=None) -> None:
    """Drop the loaded IndicF5 model (model_manager unload callback)."""
    _INDICF5_CACHE["model"] = None


def _load_indicf5_model():
    """Load IndicF5 through the model manager, or ``None`` if unavailable.

    A 4 GB RTX 2050 can only host IndicF5 when enough VRAM is free; otherwise we
    return ``None`` so the caller cleanly falls back to edge-tts.
    """
    with _INDICF5_LOCK:
        if _INDICF5_CACHE["model"] is not None:
            return _INDICF5_CACHE["model"]
        if _INDICF5_CACHE["failed"]:
            return None
        if not _indicf5_available():
            _INDICF5_CACHE["failed"] = True
            _INDICF5_CACHE["reason"] = "indicf5 package not installed"
            logger.info("IndicF5 not installed; edge-tts will be used")
            return None
        try:
            import model_manager

            device = model_manager.before_load(
                "tts_local",
                unload=_release_indicf5,
                required_gb=INDICF5_MIN_VRAM_GB,
            )
            if device != "cuda":
                model_manager.unload_active("tts_local")
                _INDICF5_CACHE["failed"] = True
                _INDICF5_CACHE["reason"] = (
                    f"needs {INDICF5_MIN_VRAM_GB:.1f} GB free VRAM"
                )
                logger.warning(
                    "IndicF5 needs CUDA VRAM (%.1f GB free); using edge-tts",
                    INDICF5_MIN_VRAM_GB,
                )
                return None

            import torch

            model = None
            try:
                import indicf5

                if hasattr(indicf5, "IndicF5"):
                    model = indicf5.IndicF5.from_pretrained(INDICF5_MODEL_NAME)
                elif hasattr(indicf5, "load_model"):
                    model = indicf5.load_model(INDICF5_MODEL_NAME)
            except ImportError:
                model = None
            if model is None:
                from transformers import AutoModel

                model = AutoModel.from_pretrained(
                    INDICF5_MODEL_NAME, trust_remote_code=True
                )

            if hasattr(model, "to"):
                model = model.to("cuda")
            if hasattr(model, "half"):
                try:
                    model = model.half()
                except Exception:  # noqa: BLE001
                    pass
            if hasattr(model, "eval"):
                model.eval()

            _INDICF5_CACHE["model"] = model
            _INDICF5_CACHE["failed"] = False
            model_manager.mark_active(model, "cuda")
            return model
        except Exception as exc:  # noqa: BLE001
            _INDICF5_CACHE["failed"] = True
            _INDICF5_CACHE["reason"] = str(exc)
            logger.warning("Could not load IndicF5 (%s); using edge-tts", exc)
            try:
                import model_manager

                model_manager.unload_active("tts_local")
            except Exception:  # noqa: BLE001
                pass
            return None


def _as_numpy(audio):
    if hasattr(audio, "detach"):
        audio = audio.detach().to("cpu").float().numpy()
    import numpy as np

    return np.asarray(audio, dtype="float32").reshape(-1)


def _write_audio_array(audio, wav_path: str) -> None:
    """Write a waveform (numpy/torch, scalar or ``(array, sr)``) to a WAV file."""
    import numpy as np

    def _as_scalar(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        try:
            flat = _as_numpy(value)
        except Exception:  # noqa: BLE001
            return None
        if flat.size == 1:
            return float(flat[0])
        return None

    sample_rate = INDICF5_SAMPLE_RATE
    if isinstance(audio, tuple) and len(audio) == 2:
        first, second = audio
        scalar_second = _as_scalar(second)
        if scalar_second is not None:
            audio, sample_rate = first, int(scalar_second)
        else:
            scalar_first = _as_scalar(first)
            if scalar_first is not None:
                audio, sample_rate = second, int(scalar_first)
    elif isinstance(audio, dict):
        payload = audio
        audio = payload.get("audio")
        if audio is None:
            audio = payload.get("waveform")
        if audio is None:
            audio = payload.get("wav")
        try:
            sample_rate = int(
                payload.get("sample_rate")
                or payload.get("sr")
                or INDICF5_SAMPLE_RATE
            )
        except (TypeError, ValueError):
            sample_rate = INDICF5_SAMPLE_RATE

    samples = _as_numpy(audio)
    if samples.size == 0:
        raise ValueError("IndicF5 returned empty audio")

    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak > 1.5:  # already integer-scaled
        pcm = samples.astype(np.int16)
    else:
        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)

    with wave.open(wav_path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())


def _indicf5_generate(model, text: str, ref_audio_path: str, ref_text: str):
    """Call an IndicF5 model across likely APIs, returning its audio output."""
    attempts = (
        lambda: model.generate(
            text=text, ref_audio_path=ref_audio_path, ref_text=ref_text
        ),
        lambda: model.generate(text, ref_audio_path=ref_audio_path, ref_text=ref_text),
        lambda: model(text, ref_audio_path=ref_audio_path, ref_text=ref_text),
        lambda: model(text, ref_audio_path, ref_text),
        lambda: model(text, ref_audio=ref_audio_path, ref_text=ref_text),
    )
    last_error: Optional[BaseException] = None
    for attempt in attempts:
        try:
            return attempt()
        except TypeError as exc:  # incompatible signature, try the next form
            last_error = exc
            continue
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
    if last_error is not None:
        logger.warning("IndicF5 generation failed (%s)", last_error)
    return None


def _mms_available() -> bool:
    """Return ``True`` when torch + transformers VITS support can be imported."""
    try:
        import torch  # noqa: F401
        from transformers import AutoTokenizer, VitsModel  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _release_mms_model(_handle=None) -> None:
    """Drop the loaded MMS Tamil model and tokenizer (unload callback)."""
    _MMS_CACHE["model"] = None
    _MMS_CACHE["tokenizer"] = None
    _MMS_CACHE["device"] = "cpu"


def _load_mms_model():
    """Load ``facebook/mms-tts-tam`` through the model manager.

    Returns ``(model, tokenizer)`` or ``None`` when transformers/torch is
    missing or loading fails. Runs on CUDA or CPU as directed by
    :func:`model_manager.before_load` with a 0.6 GB VRAM requirement.
    """
    with _MMS_LOCK:
        model = _MMS_CACHE["model"]
        tokenizer = _MMS_CACHE["tokenizer"]
        if model is not None and tokenizer is not None:
            return model, tokenizer
        if _MMS_CACHE["failed"]:
            return None
        if not _mms_available():
            _MMS_CACHE["failed"] = True
            _MMS_CACHE["reason"] = "torch/transformers not installed"
            logger.info(
                "MMS Tamil unavailable (torch/transformers not installed)"
            )
            return None
        try:
            import model_manager

            device = model_manager.before_load(
                "tts_local",
                unload=_release_mms_model,
                required_gb=MMS_MIN_VRAM_GB,
            )
            from transformers import AutoTokenizer, VitsModel

            tokenizer = AutoTokenizer.from_pretrained(MMS_MODEL_NAME)
            model = VitsModel.from_pretrained(MMS_MODEL_NAME)
            if hasattr(model, "to"):
                model = model.to(device)
            if hasattr(model, "eval"):
                model.eval()

            _MMS_CACHE["model"] = model
            _MMS_CACHE["tokenizer"] = tokenizer
            _MMS_CACHE["device"] = device
            _MMS_CACHE["failed"] = False
            model_manager.mark_active(model, device)
            return model, tokenizer
        except Exception as exc:  # noqa: BLE001
            _MMS_CACHE["model"] = None
            _MMS_CACHE["tokenizer"] = None
            _MMS_CACHE["failed"] = True
            _MMS_CACHE["reason"] = str(exc)
            logger.warning("Could not load MMS Tamil model (%s)", exc)
            try:
                import model_manager

                model_manager.unload_active("tts_local")
            except Exception:  # noqa: BLE001
                pass
            return None


def _apply_rate_to_waveform(audio, rate: Optional[str]):
    """Resample a 16 kHz mono waveform to honor a percent ``rate`` setting."""
    try:
        import numpy as np

        samples = np.asarray(audio, dtype="float32").reshape(-1)
    except Exception:  # noqa: BLE001
        return audio
    speed = _rate_multiplier(rate)
    if samples.size < 2 or abs(speed - 1.0) < 0.01:
        return samples
    speed = min(max(speed, 0.5), 2.0)
    new_length = max(1, int(round(samples.size / speed)))
    old_x = np.linspace(0.0, 1.0, samples.size, dtype="float64")
    new_x = np.linspace(0.0, 1.0, new_length, dtype="float64")
    return np.interp(new_x, old_x, samples).astype("float32")


def _synthesize_mms(
    text: str,
    out_path: str,
    preset: dict,
) -> Optional[str]:
    """Synthesize Tamil speech with MMS VITS; return WAV/MP3 path or ``None``."""
    loaded = _load_mms_model()
    if loaded is None:
        return None
    model, tokenizer = loaded
    device = _MMS_CACHE.get("device") or "cpu"
    wav_path = os.path.splitext(out_path)[0] + ".wav"
    try:
        import torch

        inputs = tokenizer(text, return_tensors="pt")
        model_device = device
        try:
            model_device = next(model.parameters()).device
        except Exception:  # noqa: BLE001
            pass
        inputs = {
            key: value.to(model_device) if hasattr(value, "to") else value
            for key, value in inputs.items()
        }
        with torch.no_grad():
            output = model(**inputs).waveform
        waveform = _apply_rate_to_waveform(
            _as_numpy(output), preset.get("rate")
        )
        _write_audio_array((waveform, MMS_SAMPLE_RATE), wav_path)
        if not _is_valid_wav(wav_path):
            _remove_file(wav_path)
            return None
        return _convert_wav_to_mp3(wav_path, out_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("MMS Tamil synthesis failed (%s)", exc)
        _remove_file(wav_path)
        return None
    finally:
        # MMS is only used when explicitly requested; unload it right away so
        # its RAM/VRAM is never held between dialogue lines.
        try:
            import model_manager

            model_manager.unload_active("tts_local")
        except Exception:  # noqa: BLE001
            pass


def _synthesize_indicf5(
    text: str,
    out_path: str,
    ref_audio_path: Optional[str],
    ref_text: Optional[str],
    preset: dict,
) -> Optional[str]:
    """Experimental voice cloning with IndicF5; ``None`` means "fall back"."""
    if not ref_audio_path or not os.path.isfile(ref_audio_path):
        logger.warning("IndicF5 requested without a valid reference clip")
        return None
    ref_text = str(ref_text or "").strip()
    if not ref_text:
        logger.warning("IndicF5 requested without reference text")
        return None

    model = _load_indicf5_model()
    if model is None:
        return None

    wav_path = os.path.splitext(out_path)[0] + ".wav"
    try:
        audio = _indicf5_generate(model, text, ref_audio_path, ref_text)
        if audio is None:
            return None
        _write_audio_array(audio, wav_path)
        if not _is_valid_wav(wav_path):
            return None
        return _convert_wav_to_mp3(wav_path, out_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IndicF5 synthesis failed (%s); falling back", exc)
        _remove_file(wav_path)
        return None
    finally:
        # Always release the cloned-voice model and flush CUDA memory; a 4 GB
        # card cannot keep IndicF5 resident between dialogue lines.
        try:
            import model_manager

            model_manager.unload_active("tts_local")
        except Exception:  # noqa: BLE001
            pass


def _verba_endpoint() -> str:
    """Return the configured Verba TTS endpoint, or an empty string."""
    return str(os.environ.get(VERBA_TTS_ENDPOINT_ENV) or "").strip()


def _verba_voice(preset: dict) -> str:
    """Pick the Verba voice name for the resolved gender."""
    gender = _normalize_gender(preset.get("gender")) or "male"
    if gender == "female":
        return (
            str(os.environ.get(VERBA_TTS_FEMALE_VOICE_ENV) or "").strip()
            or VERBA_TTS_DEFAULT_FEMALE_VOICE
        )
    return (
        str(os.environ.get(VERBA_TTS_MALE_VOICE_ENV) or "").strip()
        or VERBA_TTS_DEFAULT_MALE_VOICE
    )


def _verba_speed(preset: dict) -> float:
    speed = 1.0 + _parse_prosody(preset.get("rate")) / 100.0
    return round(min(max(speed, 0.5), 2.0), 3)


def _write_verba_audio(body: bytes, out_path: str) -> Optional[str]:
    """Persist Verba response bytes as a valid MP3/WAV path, else ``None``."""
    if not body:
        return None
    if body[:4] == b"RIFF":
        wav_path = os.path.splitext(out_path)[0] + ".wav"
        with open(wav_path, "wb") as handle:
            handle.write(body)
        if not _is_valid_wav(wav_path):
            _remove_file(wav_path)
            return None
        return _convert_wav_to_mp3(wav_path, out_path)
    with open(out_path, "wb") as handle:
        handle.write(body)
    if _is_valid_mp3(out_path):
        return out_path
    _remove_file(out_path)
    return None


def _synthesize_verba(text: str, out_path: str, preset: dict) -> Optional[str]:
    """Synthesize Tamil speech with an optional Verba TTS HTTP endpoint.

    Sends a small JSON request (text, gender-matched voice, speed multiplier)
    with a hard 15-second timeout. Returns a valid audio path or ``None`` so
    callers fall back to edge-tts when the endpoint is unset or fails.
    """
    import base64
    import json
    import urllib.request

    endpoint = _verba_endpoint()
    if not endpoint:
        logger.info("VERBA_TTS_ENDPOINT is unset; using edge-tts")
        return None

    payload = {
        "text": text,
        "voice": _verba_voice(preset),
        "gender": preset.get("gender") or "male",
        "speed": _verba_speed(preset),
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "audio/mpeg, audio/wav, application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=VERBA_TTS_TIMEOUT) as response:
            content_type = str(response.headers.get("Content-Type") or "").lower()
            body = response.read()
    except Exception as exc:  # noqa: BLE001 - any network/provider error => fallback
        logger.warning("Verba TTS request failed (%s); falling back to edge-tts", exc)
        return None

    if "json" in content_type or body.lstrip()[:1] in (b"{", b"["):
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            logger.warning("Verba TTS returned invalid JSON (%s); using edge-tts", exc)
            return None
        encoded = data.get("audio_base64") or data.get("audio") if isinstance(data, dict) else None
        audio_url = data.get("audio_url") if isinstance(data, dict) else None
        if audio_url:
            try:
                with urllib.request.urlopen(
                    str(audio_url), timeout=VERBA_TTS_TIMEOUT
                ) as response:
                    body = response.read()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Verba TTS audio download failed (%s)", exc)
                return None
        elif isinstance(encoded, str) and encoded:
            try:
                body = base64.b64decode(encoded)
            except (ValueError, TypeError):
                return None
        else:
            return None

    return _write_verba_audio(body, out_path)


def _synthesize_verba_block(entry: dict) -> str:
    """Synthesize one entry with Verba TTS, falling back to edge-tts."""
    audio = _synthesize_verba(entry["text"], entry["out_path"], entry["preset"])
    if audio:
        return audio
    logger.warning(
        "Verba TTS unavailable for %s; falling back to edge-tts", entry["label"]
    )
    return _synthesize_with_fallback(
        entry["text"], entry["out_path"], entry["preset"], entry["label"]
    )


def _resolve_block_engine(
    block: dict, default_voice_engine: Optional[str] = None
) -> tuple:
    """Return ``(engine, ref_audio_path, ref_text)`` for a dialogue block."""
    raw_engine = default_voice_engine or block.get("engine") or "edge-tts"
    engine = str(raw_engine).strip().lower().replace("_", "-")
    if engine in ("edge",):
        engine = "edge-tts"
    if engine in ("mms", "mms-tamil-offline"):
        engine = "mms-tamil"
    if engine in ("verba", "verbatts", "verba-tts", "verba-tts-provider"):
        engine = "verba-tts"
    if engine not in TTS_ENGINES:
        engine = "edge-tts"
    ref_audio_path = block.get("ref_audio_path") or block.get("ref_audio")
    ref_text = block.get("ref_text")
    if engine == "indicf5" and (
        not ref_audio_path or not os.path.isfile(str(ref_audio_path)) or not ref_text
    ):
        logger.warning(
            "Block %s requested IndicF5 without reference audio/text; using edge-tts",
            block.get("id", "?"),
        )
        engine = "edge-tts"
    return engine, ref_audio_path, ref_text


def _synthesize_mms_block(entry: dict) -> str:
    """Synthesize one entry with the offline MMS Tamil engine."""
    audio = _synthesize_mms(
        entry["text"], entry["out_path"], entry["preset"]
    )
    if audio:
        return audio
    logger.warning(
        "MMS Tamil unavailable for %s; trying pyttsx3/SAPI", entry["label"]
    )
    try:
        return _synthesize_offline(
            entry["text"], entry["out_path"], entry["preset"]
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"Audio generation failed for {entry['label']}: MMS Tamil was "
            f"unavailable and pyttsx3/SAPI fallback also failed ({exc})"
        ) from exc


def _synthesize_block_audio(entry: dict) -> str:
    """Synthesise one entry with its chosen engine, falling back to edge-tts."""
    if entry.get("engine") == "verba-tts":
        return _synthesize_verba_block(entry)
    if entry.get("engine") == "indicf5":
        cloned = _synthesize_indicf5(
            entry["text"],
            entry["out_path"],
            entry.get("ref_audio_path"),
            entry.get("ref_text"),
            entry["preset"],
        )
        if cloned:
            return cloned
        logger.warning(
            "IndicF5 unavailable for %s; falling back to edge-tts", entry["label"]
        )
    return _synthesize_with_fallback(
        entry["text"], entry["out_path"], entry["preset"], entry["label"]
    )


def _rate_multiplier(rate: Optional[str]) -> float:
    try:
        return 1.0 + float(str(rate or "0").replace("%", "").strip()) / 100.0
    except (TypeError, ValueError):
        return 1.0


def _pyttsx3_to_wav(pyttsx3, text: str, wav_path: str, preset: dict) -> None:
    """Render ``text`` to ``wav_path`` using pyttsx3/Windows SAPI."""
    pythoncom = None
    try:  # COM must be initialised when called from a worker thread.
        import pythoncom  # type: ignore[import-not-found]

        pythoncom.CoInitialize()
    except Exception:  # noqa: BLE001
        pythoncom = None

    engine = None
    try:
        engine = pyttsx3.init()

        try:  # Prefer an installed Tamil/SAPI voice when one exists.
            for voice in engine.getProperty("voices") or []:
                haystack = " ".join(
                    str(getattr(voice, attr, "")) for attr in ("id", "name", "languages")
                ).lower()
                if "tamil" in haystack or "ta-in" in haystack or "ta_in" in haystack:
                    engine.setProperty("voice", voice.id)
                    break
        except Exception:  # noqa: BLE001
            pass

        try:
            base_rate = int(engine.getProperty("rate") or 200)
            engine.setProperty(
                "rate",
                max(80, min(int(base_rate * _rate_multiplier(preset.get("rate"))), 400)),
            )
        except Exception:  # noqa: BLE001
            pass

        try:
            volume = 1.0 + _parse_prosody(preset.get("volume")) / 100.0
            engine.setProperty("volume", min(max(volume, 0.0), 1.0))
        except Exception:  # noqa: BLE001
            pass

        if os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass

        engine.save_to_file(text, wav_path)
        engine.runAndWait()
    finally:
        if engine is not None:
            try:
                engine.stop()
            except Exception:  # noqa: BLE001
                pass
        if pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:  # noqa: BLE001
                pass


def _sapi_powershell_to_wav(text: str, wav_path: str) -> None:
    """Render text through Windows SAPI via PowerShell (no audio device needed)."""
    if os.name != "nt":
        raise RuntimeError("Windows SAPI fallback is only available on Windows")

    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SetOutputToWaveFile($env:KADHAI_TTS_WAV); "
        "$s.Speak($env:KADHAI_TTS_TEXT); "
        "$s.Dispose()"
    )
    env = dict(os.environ)
    env["KADHAI_TTS_TEXT"] = text
    env["KADHAI_TTS_WAV"] = wav_path
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        check=True,
        capture_output=True,
        timeout=180,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _synthesize_offline(text: str, out_path: str, preset: dict) -> str:
    """Synthesise with pyttsx3 (Windows SAPI) and return the usable audio path.

    If pyttsx3 cannot produce audio (some headless/COM setups), Windows SAPI is
    invoked through PowerShell as a second offline fallback. The WAV produced by
    SAPI is converted to MP3 with FFmpeg when available; otherwise the WAV path
    is returned so rendering can still proceed.
    """
    wav_path = os.path.splitext(out_path)[0] + ".wav"

    # Track the offline voice engine as the active heavyweight model so any
    # CUDA OCR/translator weights are unloaded before we synthesise on CPU.
    try:
        import model_manager

        model_manager.before_load("tts_local", unload=None)
        model_manager.mark_active(None, "cpu")
    except Exception:  # noqa: BLE001 - never block TTS on the manager
        pass

    try:
        import pyttsx3
    except Exception as exc:  # noqa: BLE001
        pyttsx3 = None  # type: ignore[assignment]
        logger.warning("pyttsx3 is not available (%s); trying Windows SAPI", exc)

    if pyttsx3 is not None:
        try:
            _pyttsx3_to_wav(pyttsx3, text, wav_path, preset)
        except Exception as exc:  # noqa: BLE001
            logger.warning("pyttsx3 TTS failed (%s); trying Windows SAPI", exc)

    if not os.path.exists(wav_path) or os.path.getsize(wav_path) == 0:
        try:
            _sapi_powershell_to_wav(text, wav_path)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "Offline TTS failed: pyttsx3 could not produce audio and the "
                f"Windows SAPI fallback also failed ({exc})"
            ) from exc

    if not _is_valid_wav(wav_path):
        raise RuntimeError("Offline TTS produced no valid WAV audio")

    # SAPI often writes 0xFFFFFFFF chunk sizes; repair the RIFF header so both
    # FFmpeg and MoviePy read the exact duration without warnings.
    _repair_wav_header(Path(wav_path))

    ffmpeg = _find_ffmpeg()
    if ffmpeg and out_path.lower().endswith(".mp3"):
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-fflags",
                    "+genpts",
                    "-i",
                    wav_path,
                    "-codec:a",
                    "libmp3lame",
                    "-qscale:a",
                    "4",
                    out_path,
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
            if _is_valid_mp3(out_path):
                try:
                    os.remove(wav_path)
                except OSError:
                    pass
                return out_path
            _remove_file(out_path)
            logger.warning("FFmpeg produced an invalid MP3; using the WAV file instead")
        except Exception as exc:  # noqa: BLE001
            _remove_file(out_path)
            logger.warning("FFmpeg MP3 conversion failed (%s); using WAV instead", exc)

    return wav_path


def _remove_file(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def cleanup_invalid_preview_files(directory: Optional[str] = None) -> List[str]:
    """Delete corrupt previews and stale per-line audio before a batch render.

    Removes ``preview_*.mp3`` files whose header/size fail validation, plus any
    leftover ``line_*.wav`` / ``line_*.mp3`` clips that are *not* a valid audio
    file. Valid ``line_*`` clips are kept so already-generated audio from
    "Generate All Voices" (or a previous run) can be reused instead of being
    re-synthesised. Returns the removed paths.
    """
    target = directory or AUDIO_DIR
    removed: List[str] = []
    try:
        names = os.listdir(target)
    except OSError:
        return removed
    for name in names:
        lower = name.lower()
        path = os.path.join(target, name)
        if name.startswith("preview_") and lower.endswith(".mp3"):
            if not _is_valid_mp3(path):
                _remove_file(path)
                removed.append(path)
        elif name.startswith("line_") and lower.endswith((".wav", ".mp3")):
            if not _is_valid_audio_file(path):
                _remove_file(path)
                removed.append(path)
    return removed


async def _synthesize_with_retry_async(
    text: str,
    out_path: str,
    preset: dict,
    label,
    semaphore: asyncio.Semaphore,
) -> bool:
    """Attempt edge-tts up to ``EDGE_MAX_ATTEMPTS`` with backoff.

    Returns ``True`` when a non-empty audio file was written, otherwise logs
    the final failure and returns ``False`` so the caller can use offline TTS.
    """
    last_error: Optional[BaseException] = None

    for attempt in range(EDGE_MAX_ATTEMPTS):
        _remove_file(out_path)
        try:
            async with semaphore:
                await _synthesize(
                    text,
                    out_path,
                    preset["voice"],
                    preset["pitch"],
                    preset["rate"],
                    preset.get("volume", "+0%"),
                )
            if _is_valid_mp3(out_path):
                return True
            _remove_file(out_path)
            last_error = RuntimeError("edge-tts produced an invalid/empty MP3")
        except Exception as exc:  # noqa: BLE001 - NoAudioReceived/network drops
            last_error = exc

        if attempt < EDGE_MAX_ATTEMPTS - 1:
            delay = EDGE_BACKOFF_SECONDS[
                min(attempt, len(EDGE_BACKOFF_SECONDS) - 1)
            ]
            logger.warning(
                "edge-tts attempt %d/%d failed for %s (%s: %s); retrying in %.1fs",
                attempt + 1,
                EDGE_MAX_ATTEMPTS,
                label,
                type(last_error).__name__,
                last_error,
                delay,
            )
            await asyncio.sleep(delay)

    logger.warning(
        "edge-tts failed after %d attempts for %s (%s: %s)",
        EDGE_MAX_ATTEMPTS,
        label,
        type(last_error).__name__,
        last_error,
    )
    print(
        f"[tts] edge-tts failed for {label} after {EDGE_MAX_ATTEMPTS} attempts: "
        f"{type(last_error).__name__}: {last_error}",
        flush=True,
    )
    return False


def _offline_fallback(text: str, out_path: str, preset: dict, label) -> str:
    """Try lightweight offline MMS Tamil first, then pyttsx3/Windows SAPI."""
    logger.warning("Using offline MMS Tamil TTS fallback for %s", label)
    try:
        mms_audio = _synthesize_mms(text, out_path, preset)
        if mms_audio:
            logger.info("MMS Tamil offline fallback succeeded for %s", label)
            return mms_audio
        logger.warning(
            "MMS Tamil unavailable for %s; falling back to pyttsx3/SAPI", label
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "MMS Tamil fallback failed for %s (%s); trying pyttsx3/SAPI",
            label,
            exc,
        )
    try:
        return _synthesize_offline(text, out_path, preset)
    except Exception as fallback_exc:  # noqa: BLE001
        raise RuntimeError(
            f"Audio generation failed for {label}: edge-tts failed after "
            f"{EDGE_MAX_ATTEMPTS} attempts, MMS Tamil was unavailable and "
            f"offline pyttsx3/SAPI fallback also failed ({fallback_exc})"
        ) from fallback_exc


def _synthesize_with_fallback(
    text: str,
    out_path: str,
    preset: dict,
    label,
) -> str:
    """Try edge-tts with retries, then fall back to offline TTS."""

    async def runner() -> bool:
        semaphore = asyncio.Semaphore(_edge_concurrency())
        return await _synthesize_with_retry_async(
            text, out_path, preset, label, semaphore
        )

    if asyncio.run(runner()):
        return out_path
    return _offline_fallback(text, out_path, preset, label)


def _synthesize_batch(
    jobs: List[tuple],
    on_done: Optional[Callable[[bool], None]] = None,
) -> List[bool]:
    """Run edge-tts jobs concurrently, capped by ``EDGE_MAX_CONCURRENCY``.

    ``on_done`` (when given) is called with each job's success flag as soon as
    that job finishes, so callers can stream per-line preparation progress.
    """

    async def runner() -> List[bool]:
        semaphore = asyncio.Semaphore(_edge_concurrency())

        async def run_one(text, out_path, preset, label) -> bool:
            ok = await _synthesize_with_retry_async(
                text, out_path, preset, label, semaphore
            )
            if on_done is not None:
                on_done(ok)
            return ok

        return await asyncio.gather(
            *[run_one(text, out_path, preset, label) for text, out_path, preset, label in jobs]
        )

    return asyncio.run(runner())


def _tts_cache_path(directory: str) -> str:
    return os.path.join(directory, TTS_CACHE_FILENAME)


def _tts_journal_path(directory: str) -> str:
    return os.path.join(directory, TTS_CACHE_JOURNAL)


def _normalize_audio_key(path: str) -> str:
    return os.path.abspath(str(path))


def _valid_cache_entry(value) -> bool:
    return isinstance(value, dict) and bool(str(value.get("fingerprint") or ""))


def _load_tts_cache(directory: str) -> dict:
    path = _tts_cache_path(directory)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        data = {}
    merged = {
        str(key): value
        for key, value in (data.items() if isinstance(data, dict) else [])
        if _valid_cache_entry(value)
    }
    # Replay the journal written after the last compaction. A torn final line
    # from a crash is skipped, so every fully written line survives a restart.
    try:
        with open(_tts_journal_path(directory), "r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    key, value = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if _valid_cache_entry(value):
                    merged[str(key)] = value
    except (OSError, ValueError, TypeError):
        pass
    return merged


def _compact_tts_cache(directory: str) -> None:
    """Merge the journal into the main cache file, then truncate it."""
    path = _tts_cache_path(directory)
    journal_path = _tts_journal_path(directory)
    with _TTS_CACHE_LOCK, locked(_tts_cache_path(directory)):
        merged = _load_tts_cache(directory)
        temp_path = f"{path}.tmp"
        try:
            os.makedirs(directory, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
            _remove_file(journal_path)
        except (OSError, TypeError, ValueError):
            _remove_file(temp_path)


def _save_tts_cache(directory: str, updates: dict) -> None:
    """Durably record cache entries in O(1) per entry.

    Entries are appended to ``tts_cache.journal.jsonl`` and folded into
    ``tts_cache.json`` once the journal grows past
    :data:`TTS_CACHE_COMPACT_BYTES` (or on :func:`flush_tts_cache`).
    """
    entries = {
        str(key): value for key, value in (updates or {}).items()
        if _valid_cache_entry(value)
    }
    if not entries:
        return
    journal_path = _tts_journal_path(directory)
    with _TTS_CACHE_LOCK, locked(_tts_cache_path(directory)):
        try:
            os.makedirs(directory, exist_ok=True)
            with open(journal_path, "a", encoding="utf-8") as handle:
                for key, value in entries.items():
                    handle.write(
                        json.dumps([key, value], ensure_ascii=False, separators=(",", ":"))
                        + "\n"
                    )
                handle.flush()
                os.fsync(handle.fileno())
        except (OSError, TypeError, ValueError):
            return
    try:
        oversized = os.path.getsize(journal_path) > TTS_CACHE_COMPACT_BYTES
    except OSError:
        oversized = False
    if oversized:
        _compact_tts_cache(directory)


def flush_tts_cache(directory: str) -> None:
    """Fold pending journal entries into ``tts_cache.json`` (safe to call often)."""
    try:
        empty = os.path.getsize(_tts_journal_path(directory)) == 0
    except OSError:
        return
    if not empty:
        _compact_tts_cache(directory)


def _file_signature(path: Optional[str]) -> Optional[list]:
    value = str(path or "").strip()
    if not value or not os.path.isfile(value):
        return None
    try:
        stat = os.stat(value)
        return [os.path.abspath(value), int(stat.st_size), int(stat.st_mtime_ns)]
    except OSError:
        return None


def _tts_fingerprint(
    text: str,
    speaker: str,
    preset: dict,
    engine: str,
    ref_audio_path: Optional[str],
    ref_text: Optional[str],
) -> str:
    payload = {
        "version": TTS_CACHE_VERSION,
        "text": str(text or ""),
        "speaker": str(speaker or ""),
        "gender": preset.get("gender"),
        "emotion": preset.get("emotion"),
        "voice": preset.get("voice"),
        "pitch": preset.get("pitch"),
        "rate": preset.get("rate"),
        "volume": preset.get("volume"),
        "engine": str(engine or ""),
        "ref_text": str(ref_text or "") if engine == "indicf5" else "",
        "ref_audio": _file_signature(ref_audio_path) if engine == "indicf5" else None,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cached_tts_duration(cache: dict, path: str, fingerprint: str) -> Optional[float]:
    record = cache.get(_normalize_audio_key(path))
    if not isinstance(record, dict) or record.get("fingerprint") != fingerprint:
        return None
    try:
        duration = float(record.get("duration"))
        if duration > 0:
            return duration
    except (TypeError, ValueError):
        pass
    return 0.0


def _low_memory_cleanup(engine: Optional[str] = None) -> None:
    if not resource_manager.resource_manager.low_memory_enabled():
        return
    if engine and engine != "edge-tts":
        try:
            import model_manager

            model_manager.unload_active("tts_local")
        except Exception:  # noqa: BLE001
            pass
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass


def generate_audio(
    blocks: List[dict],
    audio_dir: Optional[str] = None,
    emotion_override: Optional[str] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    reuse_existing: bool = True,
    parent_job_id: Optional[str] = None,
    default_voice_engine: Optional[str] = None,
    acquire_resources: bool = True,
    on_line_complete: Optional[Callable[[dict], None]] = None,
    control_callback: Optional[Callable[[], None]] = None,
) -> List[dict]:
    """Generate one MP3 per dialogue block with the configured voice.

    Cache reuse validates the spoken text, speaker/preset (voice, pitch, rate,
    emotion, volume), engine and IndicF5 reference against a metadata sidecar.
    Changed inputs regenerate their line; a crash-resume can reuse a valid
    ``line_NNNN`` clip even before its path was written to ``project.json``.
    """
    tts_job_id = f"tts-{int(time.time() * 1000)}"
    holds_resources = False
    target_dir = audio_dir or AUDIO_DIR
    if acquire_resources:
        allowed, reason = resource_manager.resource_manager.acquire(
            "tts", tts_job_id, required_ram_gb=0.2, parent_job_id=parent_job_id
        )
        if not allowed:
            raise RuntimeError(f"TTS synthesis rejected: {reason}")
        holds_resources = True
    try:
        target_dir = audio_dir or AUDIO_DIR
        os.makedirs(target_dir, exist_ok=True)
        cleanup_invalid_preview_files(target_dir)
        tts_cache = _load_tts_cache(target_dir)

        entries: List[dict] = []
        edge_jobs: List[tuple] = []
        for block in blocks:
            if block.get("translation_failed") and not str(block.get("tamil_text") or "").strip():
                continue
            text = _normalize_spoken_text(block.get("tamil_text") or block.get("original_text") or "")
            if (
                not text
                or text in _PLACEHOLDER_TRANSLATIONS
                or not _has_pronounceable_text(text)
            ):
                continue

            speaker = str(
                block.get("speaker") or block.get("role") or "Narrator"
            ).strip() or "Narrator"
            preset = _resolve_preset(speaker, block, emotion_override)
            speaker = _preset_name_for_gender(speaker, preset["gender"])
            engine, ref_audio_path, ref_text = _resolve_block_engine(
                block, default_voice_engine
            )

            block_id = block.get("id", len(entries) + 1)
            out_path = os.path.join(target_dir, f"line_{int(block_id):04d}.mp3")
            label = f"line {block_id}"
            fingerprint = _tts_fingerprint(
                text, speaker, preset, engine, ref_audio_path, ref_text
            )

            existing = str(block.get("audio_path") or "").strip()
            reuse_path = None
            reuse_duration = None
            if reuse_existing:
                candidates = []
                for candidate in (existing, out_path):
                    if candidate and candidate not in candidates:
                        candidates.append(candidate)
                for candidate in candidates:
                    if not _is_valid_audio_file(candidate):
                        continue
                    cached_duration = _cached_tts_duration(
                        tts_cache, candidate, fingerprint
                    )
                    if cached_duration is None:
                        continue
                    reuse_path = candidate
                    reuse_duration = cached_duration
                    break

            entry = {
                "id": block_id,
                "speaker": speaker,
                "gender": preset["gender"],
                "emotion": preset["emotion"],
                "text": text,
                "out_path": out_path,
                "preset": preset,
                "label": label,
                "engine": engine,
                "ref_audio_path": ref_audio_path,
                "ref_text": ref_text,
                "fingerprint": fingerprint,
                "reuse_path": reuse_path,
                "reuse_duration": reuse_duration,
            }
            entries.append(entry)
            if reuse_path is None and engine not in ("indicf5", "mms-tamil", "verba-tts"):
                edge_jobs.append((text, out_path, preset, label))

        total = len(entries)
        completed = sum(1 for entry in entries if entry.get("reuse_path"))

        def _report(message: str) -> None:
            if progress_callback is not None:
                try:
                    progress_callback(completed, total, message)
                except Exception:  # noqa: BLE001 - progress must never fail a render
                    pass

        _report(f"Preparing audio {completed} / {total}...")

        def _on_edge_done(_success: bool) -> None:
            nonlocal completed
            completed = min(completed + 1, total)
            _report(f"Preparing audio {completed} / {total}...")

        if control_callback is not None:
            control_callback()
        edge_successes = (
            _synthesize_batch(edge_jobs, on_done=_on_edge_done) if edge_jobs else []
        )
        edge_iter = iter(edge_successes)

        results: List[dict] = []
        finalized = 0
        for position, entry in enumerate(entries, start=1):
            reused = entry.get("reuse_path")
            try:
                if reused:
                    audio_path = reused
                else:
                    if control_callback is not None and entry["engine"] != "edge-tts":
                        control_callback()
                    if entry["engine"] == "indicf5":
                        audio_path = _synthesize_block_audio(entry)
                        completed = min(completed + 1, total)
                        _report(f"Preparing audio {completed} / {total}...")
                    elif entry["engine"] == "mms-tamil":
                        audio_path = _synthesize_mms_block(entry)
                        completed = min(completed + 1, total)
                        _report(f"Preparing audio {completed} / {total}...")
                    elif entry["engine"] == "verba-tts":
                        audio_path = _synthesize_verba_block(entry)
                        completed = min(completed + 1, total)
                        _report(f"Preparing audio {completed} / {total}...")
                    else:
                        success = next(edge_iter, False)
                        if success:
                            audio_path = entry["out_path"]
                        else:
                            audio_path = _offline_fallback(
                                entry["text"],
                                entry["out_path"],
                                entry["preset"],
                                entry["label"],
                            )
                    audio_path = _normalize_loudness(audio_path)

                duration = entry.get("reuse_duration") if reused else None
                if duration is not None and duration <= 0:
                    duration = None
                if duration is None:
                    if progress_callback is not None:
                        try:
                            progress_callback(
                                total, total, f"Checking audio durations {position} / {total}..."
                            )
                        except Exception:  # noqa: BLE001
                            pass
                    duration = _get_audio_duration(Path(audio_path))
                _save_tts_cache(
                    target_dir,
                    {
                        _normalize_audio_key(audio_path): {
                            "fingerprint": entry["fingerprint"],
                            "duration": float(duration or 0.0),
                        }
                    },
                )
            except Exception as exc:  # noqa: BLE001 - log the exact failing line
                logger.error(
                    "Audio preparation failed for %s (%s): %s",
                    entry.get("label"),
                    entry.get("out_path"),
                    exc,
                )
                print(
                    f"[tts] line {entry.get('label')} (index {position}/{total}) "
                    f"failed: {exc}",
                    flush=True,
                )
                raise

            finalized += 1
            if progress_callback is not None:
                try:
                    progress_callback(
                        total, total, f"Finalizing audio {finalized} / {total}..."
                    )
                except Exception:  # noqa: BLE001
                    pass
            result = {
                "id": entry["id"],
                "speaker": entry["speaker"],
                "gender": entry.get("gender"),
                "emotion": entry["emotion"],
                "text": entry["text"],
                "audio_path": audio_path,
                "engine": entry["engine"],
                "duration": duration,
            }
            results.append(result)
            _low_memory_cleanup(entry.get("engine"))
            if on_line_complete is not None:
                on_line_complete(result)

        _report(f"Preparing audio {total} / {total}...")
        return results
    finally:
        try:
            flush_tts_cache(target_dir)
        except Exception:  # noqa: BLE001 - cache compaction must never fail a job
            pass
        if holds_resources:
            resource_manager.resource_manager.release("tts", tts_job_id)

def _normalize_spoken_text(value: object) -> str:
    """Normalize mixed Tamil/English text without altering Unicode words."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"([,;:])(?=[^\W\d_])", r"\1 ", text)
    return text


def synthesize_line(
    text: str,
    speaker: str = "Male",
    pitch: Optional[str] = None,
    rate: Optional[str] = None,
    voice: Optional[str] = None,
    filename: Optional[str] = None,
    emotion: Optional[str] = None,
    engine: Optional[str] = None,
    ref_audio_path: Optional[str] = None,
    ref_text: Optional[str] = None,
    gender: Optional[str] = None,
) -> dict:
    """Synthesise a single line for voice auditioning.

    Args:
        text: Text to speak (Tamil or any supported language).
        speaker: Preset name (Male / Deep Male / Female / Narrator).
        pitch: Optional pitch override (e.g. ``+5Hz``).
        rate: Optional rate override (e.g. ``-5%``).
        voice: Optional edge-tts voice override.
        filename: Optional output filename inside ``output/audio/``.
        emotion: Optional manual emotion override.
        engine: ``"edge-tts"`` (default), experimental ``"indicf5"``,
            ``"mms-tamil"`` or ``"verba-tts"``.
        ref_audio_path: Reference clip for IndicF5 voice cloning.
        ref_text: Transcript of the reference clip.
        gender: Optional explicit ``"male"``/``"female"`` gender override.

    Returns:
        ``{"speaker", "gender", "emotion", "text", "audio_path", "duration",
        "engine"}``.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("Text is required")
    if not _has_pronounceable_text(text):
        raise ValueError("Text has no pronounceable characters to speak")

    os.makedirs(AUDIO_DIR, exist_ok=True)
    cleanup_invalid_preview_files()
    block = {"speaker": speaker}
    if gender:
        block["gender"] = gender
    if pitch:
        block["pitch"] = pitch
    if rate:
        block["rate"] = rate
    if voice:
        block["voice"] = voice
    preset = _resolve_preset(speaker, block, emotion)

    chosen_engine = str(engine or "edge-tts").strip().lower().replace("_", "-")
    if chosen_engine in ("mms", "mms-tamil-offline"):
        chosen_engine = "mms-tamil"
    if chosen_engine in ("verba", "verbatts", "verba-tts", "verba-tts-provider"):
        chosen_engine = "verba-tts"
    if chosen_engine not in TTS_ENGINES:
        chosen_engine = "edge-tts"
    if chosen_engine == "indicf5" and (
        not ref_audio_path
        or not os.path.isfile(str(ref_audio_path))
        or not ref_text
    ):
        chosen_engine = "edge-tts"

    name = filename or f"preview_{int(time.time() * 1000)}.mp3"
    out_path = os.path.join(AUDIO_DIR, name)

    if chosen_engine == "indicf5":
        audio_path = _synthesize_indicf5(
            text, out_path, ref_audio_path, ref_text, preset
        )
        if not audio_path:
            logger.warning("IndicF5 preview failed; falling back to edge-tts")
            audio_path = _synthesize_with_fallback(
                text, out_path, preset, "voice preview"
            )
    elif chosen_engine == "mms-tamil":
        audio_path = _synthesize_mms(text, out_path, preset)
        if not audio_path:
            logger.warning("MMS Tamil preview failed; trying pyttsx3/SAPI")
            audio_path = _synthesize_offline(text, out_path, preset)
    elif chosen_engine == "verba-tts":
        audio_path = _synthesize_verba(text, out_path, preset)
        if not audio_path:
            logger.warning("Verba TTS preview failed; falling back to edge-tts")
            audio_path = _synthesize_with_fallback(
                text, out_path, preset, "voice preview"
            )
    else:
        audio_path = _synthesize_with_fallback(
            text, out_path, preset, "voice preview"
        )

    audio_path = _normalize_loudness(audio_path)
    return {
        "speaker": speaker,
        "gender": preset.get("gender") or "male",
        "emotion": preset["emotion"],
        "text": text,
        "audio_path": audio_path,
        "duration": _get_audio_duration(Path(audio_path)),
        "engine": chosen_engine,
    }
