"""Multi-voice Tamil text-to-speech using edge-tts.

Synthesises each dialogue line into an individual ``.mp3`` under
``output/audio/`` and reports the exact audio duration (via MoviePy, which
uses system ffmpeg).
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import List, Optional

import edge_tts

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(_PROJECT_ROOT, "output", "audio")

VOICE_PRESETS = {
    "Male": {"voice": "ta-IN-ValluvarNeural", "pitch": "+2Hz", "rate": "+0%"},
    "Deep Male": {"voice": "ta-IN-ValluvarNeural", "pitch": "-10Hz", "rate": "-6%"},
    "Female": {"voice": "ta-IN-PallaviNeural", "pitch": "+4Hz", "rate": "+2%"},
    "Narrator": {"voice": "ta-IN-ValluvarNeural", "pitch": "-3Hz", "rate": "-2%"},
}


def _resolve_preset(speaker: str, block: dict) -> dict:
    """Return the voice preset for a speaker, allowing per-block overrides."""
    preset = dict(VOICE_PRESETS.get(speaker, VOICE_PRESETS["Narrator"]))
    for key in ("voice", "pitch", "rate"):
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


async def _synthesize(text: str, out_path: str, voice: str, pitch: str, rate: str) -> None:
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(out_path)


def generate_audio(blocks: List[dict]) -> List[dict]:
    """Generate one MP3 per dialogue block with the configured voice.

    Args:
        blocks: Dialogue items with ``tamil_text`` (or ``original_text``) and
            a ``speaker`` field (Male / Deep Male / Female / Narrator).

    Returns:
        A list of ``{"id", "speaker", "text", "audio_path", "duration"}``.
    """
    os.makedirs(AUDIO_DIR, exist_ok=True)
    results: List[dict] = []

    for block in blocks:
        text = (block.get("tamil_text") or block.get("original_text") or "").strip()
        if not text:
            continue

        speaker = block.get("speaker", "Narrator")
        preset = _resolve_preset(speaker, block)

        block_id = block.get("id", len(results) + 1)
        out_path = os.path.join(AUDIO_DIR, f"line_{int(block_id):04d}.mp3")

        asyncio.run(
            _synthesize(text, out_path, preset["voice"], preset["pitch"], preset["rate"])
        )

        results.append(
            {
                "id": block_id,
                "speaker": speaker,
                "text": text,
                "audio_path": out_path,
                "duration": _audio_duration(out_path),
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
) -> dict:
    """Synthesise a single line for voice auditioning.

    Args:
        text: Text to speak (Tamil or any supported language).
        speaker: Preset name (Male / Deep Male / Female / Narrator).
        pitch: Optional pitch override (e.g. ``+5Hz``).
        rate: Optional rate override (e.g. ``-5%``).
        voice: Optional edge-tts voice override.
        filename: Optional output filename inside ``output/audio/``.

    Returns:
        ``{"speaker", "text", "audio_path", "duration"}``.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("Text is required")

    os.makedirs(AUDIO_DIR, exist_ok=True)
    block = {"speaker": speaker}
    if pitch:
        block["pitch"] = pitch
    if rate:
        block["rate"] = rate
    if voice:
        block["voice"] = voice
    preset = _resolve_preset(speaker, block)

    name = filename or f"preview_{int(time.time() * 1000)}.mp3"
    out_path = os.path.join(AUDIO_DIR, name)

    asyncio.run(
        _synthesize(text, out_path, preset["voice"], preset["pitch"], preset["rate"])
    )

    return {
        "speaker": speaker,
        "text": text,
        "audio_path": out_path,
        "duration": _audio_duration(out_path),
    }
