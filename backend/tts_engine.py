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
import logging
import os
import re
import shutil
import subprocess
import time
from typing import List, Optional

import edge_tts

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(_PROJECT_ROOT, "output", "audio")

# edge-tts drops WebSocket responses (NoAudioReceived) when too many
# connections open at once, so cap concurrency and retry transient failures.
EDGE_MAX_CONCURRENCY = 2
EDGE_MAX_ATTEMPTS = 3
EDGE_BACKOFF_SECONDS = (0.5, 1.5)

VOICE_PRESETS = {
    "Male": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "+2Hz",
        "rate": "+0%",
        "volume": "+0%",
    },
    "Deep Male": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "-10Hz",
        "rate": "-6%",
        "volume": "+0%",
    },
    "Female": {
        "voice": "ta-IN-PallaviNeural",
        "pitch": "+4Hz",
        "rate": "+2%",
        "volume": "+0%",
    },
    "Narrator": {
        "voice": "ta-IN-ValluvarNeural",
        "pitch": "-3Hz",
        "rate": "-2%",
        "volume": "+0%",
    },
}

EMOTION_PROFILES = {
    "Neutral": {"pitch": 0, "rate": 0, "volume": 0},
    "Angry": {"pitch": 6, "rate": 10, "volume": 15},
    "Sad": {"pitch": -6, "rate": -12, "volume": -5},
    "Whisper": {"pitch": -3, "rate": -10, "volume": -25},
    "Excited": {"pitch": 8, "rate": 12, "volume": 10},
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


def _resolve_preset(
    speaker: str,
    block: dict,
    emotion_override: Optional[str] = None,
) -> dict:
    """Combine a speaker preset with the scene emotion and manual overrides."""
    preset = dict(VOICE_PRESETS.get(speaker, VOICE_PRESETS["Narrator"]))
    preset.setdefault("volume", "+0%")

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


def _audio_duration(path: str) -> float:
    """Return exact duration in seconds using MoviePy (ffmpeg backend)."""
    try:
        from moviepy.editor import AudioFileClip
    except ImportError:  # pragma: no cover - older moviepy layout
        from moviepy.audio.io.AudioFileClip import AudioFileClip

    clip = AudioFileClip(path)
    try:
        return round(float(clip.duration), 3)
    finally:
        clip.close()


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
    await communicate.save(out_path)


def _find_ffmpeg() -> Optional[str]:
    """Return a usable FFmpeg executable, preferring one bundled by MoviePy."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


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

    ffmpeg = _find_ffmpeg()
    if ffmpeg and out_path.lower().endswith(".mp3"):
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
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
    """Delete corrupt ``preview_*.mp3`` files left by failed edge-tts runs.

    Returns the list of removed paths. Safe to call at any time; only files
    whose header/size fail :func:`_is_valid_mp3` are touched.
    """
    target = directory or AUDIO_DIR
    removed: List[str] = []
    try:
        names = os.listdir(target)
    except OSError:
        return removed
    for name in names:
        if not (name.startswith("preview_") and name.lower().endswith(".mp3")):
            continue
        path = os.path.join(target, name)
        if not _is_valid_mp3(path):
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
    return False


def _offline_fallback(text: str, out_path: str, preset: dict, label) -> str:
    logger.warning("Using offline pyttsx3/SAPI TTS fallback for %s", label)
    try:
        return _synthesize_offline(text, out_path, preset)
    except Exception as fallback_exc:  # noqa: BLE001
        raise RuntimeError(
            f"Audio generation failed for {label}: edge-tts failed after "
            f"{EDGE_MAX_ATTEMPTS} attempts and offline fallback also failed "
            f"({fallback_exc})"
        ) from fallback_exc


def _synthesize_with_fallback(
    text: str,
    out_path: str,
    preset: dict,
    label,
) -> str:
    """Try edge-tts with retries, then fall back to offline TTS."""

    async def runner() -> bool:
        semaphore = asyncio.Semaphore(EDGE_MAX_CONCURRENCY)
        return await _synthesize_with_retry_async(
            text, out_path, preset, label, semaphore
        )

    if asyncio.run(runner()):
        return out_path
    return _offline_fallback(text, out_path, preset, label)


def _synthesize_batch(
    jobs: List[tuple],
) -> List[bool]:
    """Run edge-tts jobs concurrently, capped by ``EDGE_MAX_CONCURRENCY``."""

    async def runner() -> List[bool]:
        semaphore = asyncio.Semaphore(EDGE_MAX_CONCURRENCY)
        return await asyncio.gather(
            *[
                _synthesize_with_retry_async(
                    text, out_path, preset, label, semaphore
                )
                for text, out_path, preset, label in jobs
            ]
        )

    return asyncio.run(runner())


def generate_audio(
    blocks: List[dict],
    audio_dir: Optional[str] = None,
    emotion_override: Optional[str] = None,
) -> List[dict]:
    """Generate one MP3 per dialogue block with the configured voice.

    Args:
        blocks: Dialogue items with ``tamil_text`` (or ``original_text``) and
            a ``speaker`` field (Male / Deep Male / Female / Narrator).
        audio_dir: Optional output directory. Defaults to ``output/audio/``.
        emotion_override: Optional emotion applied to every line instead of
            each block's detected ``emotion``.

    Returns:
        A list of
        ``{"id", "speaker", "emotion", "text", "audio_path", "duration"}``.
    """
    target_dir = audio_dir or AUDIO_DIR
    os.makedirs(target_dir, exist_ok=True)

    entries: List[dict] = []
    jobs: List[tuple] = []
    for block in blocks:
        text = (block.get("tamil_text") or block.get("original_text") or "").strip()
        if not text or not _has_pronounceable_text(text):
            continue

        speaker = block.get("speaker", "Narrator")
        preset = _resolve_preset(speaker, block, emotion_override)

        block_id = block.get("id", len(entries) + 1)
        out_path = os.path.join(target_dir, f"line_{int(block_id):04d}.mp3")
        label = f"line {block_id}"

        entries.append(
            {
                "id": block_id,
                "speaker": speaker,
                "emotion": preset["emotion"],
                "text": text,
                "out_path": out_path,
                "preset": preset,
                "label": label,
            }
        )
        jobs.append((text, out_path, preset, label))

    successes = _synthesize_batch(jobs) if jobs else []

    results: List[dict] = []
    for entry, success in zip(entries, successes):
        if success:
            audio_path = entry["out_path"]
        else:
            audio_path = _offline_fallback(
                entry["text"], entry["out_path"], entry["preset"], entry["label"]
            )

        results.append(
            {
                "id": entry["id"],
                "speaker": entry["speaker"],
                "emotion": entry["emotion"],
                "text": entry["text"],
                "audio_path": audio_path,
                "duration": _audio_duration(audio_path),
            }
        )

    return results


def synthesize_line(
    text: str,
    speaker: str = "Male",
    pitch: Optional[str] = None,
    rate: Optional[str] = None,
    voice: Optional[str] = None,
    filename: Optional[str] = None,
    emotion: Optional[str] = None,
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

    Returns:
        ``{"speaker", "emotion", "text", "audio_path", "duration"}``.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("Text is required")
    if not _has_pronounceable_text(text):
        raise ValueError("Text has no pronounceable characters to speak")

    os.makedirs(AUDIO_DIR, exist_ok=True)
    cleanup_invalid_preview_files()
    block = {"speaker": speaker}
    if pitch:
        block["pitch"] = pitch
    if rate:
        block["rate"] = rate
    if voice:
        block["voice"] = voice
    preset = _resolve_preset(speaker, block, emotion)

    name = filename or f"preview_{int(time.time() * 1000)}.mp3"
    out_path = os.path.join(AUDIO_DIR, name)

    audio_path = _synthesize_with_fallback(text, out_path, preset, "voice preview")

    return {
        "speaker": speaker,
        "emotion": preset["emotion"],
        "text": text,
        "audio_path": audio_path,
        "duration": _audio_duration(audio_path),
    }
