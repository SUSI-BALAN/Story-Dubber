"""Unit tests for emotion detection and emotion-aware TTS presets.

Run from the repository root with:
    backend/.venv/Scripts/python.exe backend/test_emotions.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from speaker_classifier import classify_speakers, detect_emotion
from tts_engine import _resolve_preset


EMOTION_CASES = {
    "Angry": (
        "I HATE YOU!!",
        "WHAT?!",
        "STOP RIGHT NOW",
        "Damn you.",
        "You bastard.",
        "Shut up!",
    ),
    "Excited": (
        "Wow!",
        "Yay!",
        "This is amazing!",
        "I love it!",
        "Great!",
        "So happy!",
    ),
    "Sad": (
        "I'm sorry...",
        "Don't cry...",
        "Tears fell...",
        "I miss you...",
        "It hurt...",
        "I'm alone...",
        "Please stay...",
    ),
    "Whisper": (
        "(quietly) hello",
        "He said *nothing*",
        "Be quiet.",
        "Shh.",
        "It is a secret.",
        "I heard a murmur.",
        "She will whisper.",
    ),
    "Question": (
        "Are you okay?",
        'What now?"',
        "Where are you?",
    ),
    "Neutral": (
        "The sun rose.",
        "",
        "...",
    ),
}

BASE_PRESETS = {
    "Male": (2, 0, 0),
    "Deep Male": (-10, -6, 0),
    "Female": (4, 2, 0),
    "Narrator": (-3, -2, 0),
}
EMOTION_DELTAS = {
    "Neutral": (0, 0, 0),
    "Angry": (6, 10, 15),
    "Sad": (-6, -12, -5),
    "Whisper": (-3, -10, -25),
    "Excited": (8, 12, 10),
    "Question": (4, 2, 0),
}


def _fmt(value: int, unit: str) -> str:
    return f"{value:+d}{unit}"


def _expected_preset(speaker: str, emotion: str) -> dict:
    base_pitch, base_rate, base_volume = BASE_PRESETS[speaker]
    d_pitch, d_rate, d_volume = EMOTION_DELTAS[emotion]
    return {
        "pitch": _fmt(base_pitch + d_pitch, "Hz"),
        "rate": _fmt(base_rate + d_rate, "%"),
        "volume": _fmt(base_volume + d_volume, "%"),
        "emotion": emotion,
    }


def test_detect_emotion() -> None:
    for expected, texts in EMOTION_CASES.items():
        for text in texts:
            actual = detect_emotion(text)
            assert actual == expected, f"{text!r}: expected {expected}, got {actual}"
    print("PASS detect_emotion covers every emotion category")


def test_classification_includes_emotion() -> None:
    blocks = [
        {"original_text": "Where are you?", "image_path": "panel.jpg"},
        {"original_text": "I hate you!", "image_path": "panel.jpg"},
        {"original_text": "Chapter one.", "image_path": "book.pdf"},
    ]
    classify_speakers(blocks, mode="manhwa")
    assert blocks[0]["emotion"] == "Question"
    assert blocks[1]["emotion"] == "Angry"
    assert "speaker" in blocks[0] and "speaker" in blocks[1]

    blocks[2] = {"original_text": "Chapter one.", "image_path": "book.pdf"}
    classify_speakers(blocks, mode="book")
    assert blocks[2]["speaker"] == "Narrator"
    assert blocks[2]["emotion"] == "Neutral"
    print("PASS classify_speakers adds emotion beside speaker")


def test_all_speaker_emotion_combinations() -> None:
    for speaker in BASE_PRESETS:
        for emotion in EMOTION_DELTAS:
            actual = _resolve_preset(speaker, {"emotion": emotion})
            expected = _expected_preset(speaker, emotion)
            for key, value in expected.items():
                assert actual[key] == value, (
                    f"{speaker}/{emotion} {key}: expected {value}, got {actual[key]}"
                )
    print("PASS all 24 speaker/emotion prosody combinations")


def test_manual_overrides() -> None:
    preset = _resolve_preset("Female", {"emotion": "Angry"})
    assert (preset["pitch"], preset["rate"], preset["volume"]) == (
        "+10Hz",
        "+12%",
        "+15%",
    )

    preset = _resolve_preset("Male", {"emotion": "Sad"}, "Excited")
    assert preset["emotion"] == "Excited"
    assert preset["pitch"] == "+10Hz"

    preset = _resolve_preset(
        "Male",
        {"emotion": "Sad", "pitch": "+7Hz", "rate": "+1%", "volume": "-3%"},
    )
    assert (preset["pitch"], preset["rate"], preset["volume"]) == (
        "+7Hz",
        "+1%",
        "-3%",
    )
    print("PASS manual emotion and prosody overrides")


def main() -> int:
    test_detect_emotion()
    test_classification_includes_emotion()
    test_all_speaker_emotion_combinations()
    test_manual_overrides()
    print("All emotion tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
