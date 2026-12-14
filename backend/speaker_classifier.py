"""Zero-cost speaker and emotion classification for extracted dialogue.

Infers ``Male``, ``Female`` or ``Narrator`` plus a scene emotion from the text
itself so users do not have to switch the voice dropdown for every line.

Rules:
* In **Book** mode, unquoted prose is narration (``Narrator``).
* Dialogue is scored for gender / relationship cues (``oppa``, ``unnie``,
  ``hyung``, ``noona``, ``she``, ``he``, ``lady``, ``sir`` ...).
* When cues are neutral, consecutive back-and-forth speech bubbles alternate
  between ``Female`` and ``Male``.
* Punctuation, capitalisation and cue words determine ``Angry``, ``Excited``,
  ``Sad``, ``Whisper``, ``Question`` or ``Neutral`` emotion.
"""

from __future__ import annotations

import re
from typing import List, Optional

_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif")
_BOOK_EXTS = (".pdf", ".epub", ".docx", ".txt")

# Paired quote marks used to recognise speech inside book prose.
_DIALOGUE_RE = re.compile(
    r'["\u201c\u201d\u2018\u2019\'](.+?)["\u201c\u201d\u2018\u2019\']'
)
_WORD_RE = re.compile(r"[a-z']+")

_FEMALE_CUES = {
    "she",
    "her",
    "hers",
    "woman",
    "women",
    "girl",
    "lady",
    "queen",
    "sister",
    "mother",
    "mom",
    "mum",
    "wife",
    "girlfriend",
    "princess",
    "mrs",
    "ms",
    "miss",
    "aunt",
    "grandmother",
}
_MALE_CUES = {
    "he",
    "him",
    "his",
    "man",
    "men",
    "boy",
    "sir",
    "king",
    "brother",
    "father",
    "dad",
    "husband",
    "boyfriend",
    "prince",
    "mr",
    "uncle",
    "grandfather",
}
# Address terms that strongly imply the *speaker's* gender.
_FEMALE_SPEAKER_CUES = {"oppa", "unnie"}
_MALE_SPEAKER_CUES = {"hyung", "noona"}

_ALLCAPS_RE = re.compile(r"\b[A-Z]{2,}\b")
_WHISPER_PAREN_RE = re.compile(r"\([^)]+\)|\*[^*]+\*")
_ANGRY_WORDS = {
    "hate",
    "hates",
    "hated",
    "kill",
    "kills",
    "killed",
    "damn",
    "damned",
    "stop",
    "stops",
    "stopped",
    "bastard",
    "bastards",
}
_EXCITED_WORDS = {
    "wow",
    "yay",
    "amazing",
    "love",
    "loves",
    "loved",
    "great",
    "happy",
}
_SAD_WORDS = {
    "sorry",
    "cry",
    "cries",
    "crying",
    "tear",
    "tears",
    "miss",
    "misses",
    "missed",
    "hurt",
    "hurts",
    "hurting",
    "alone",
    "please",
}
_WHISPER_WORDS = {
    "quiet",
    "quietly",
    "shh",
    "shush",
    "secret",
    "secrets",
    "murmur",
    "murmurs",
    "whisper",
    "whispers",
    "whispered",
    "whispering",
}


def detect_emotion(text: str) -> str:
    """Detect a scene emotion from punctuation, casing, and cue words."""
    raw = str(text or "")
    stripped = raw.strip()
    if not stripped:
        return "Neutral"

    lower = stripped.lower()
    words = set(_WORD_RE.findall(lower))
    has_ellipsis = "..." in raw or "\u2026" in raw

    angry = (
        bool(_ALLCAPS_RE.search(raw))
        or "!!" in raw
        or "?!" in raw
        or "!?" in raw
        or "shut up" in lower
        or bool(words & _ANGRY_WORDS)
    )
    if angry:
        return "Angry"

    whisper = bool(_WHISPER_PAREN_RE.search(raw)) or bool(words & _WHISPER_WORDS)
    if whisper:
        return "Whisper"

    if has_ellipsis and words & _SAD_WORDS:
        return "Sad"

    single_exclamation = (
        raw.count("!") == 1
        and "!!" not in raw
        and "?!" not in raw
        and "!?" not in raw
    )
    if single_exclamation and words & _EXCITED_WORDS:
        return "Excited"

    if stripped.rstrip("\"'\u201c\u201d\u2018\u2019").endswith("?"):
        return "Question"

    return "Neutral"


def _infer_mode(blocks: List[dict]) -> str:
    """Infer ``manhwa`` vs ``book`` from the block image paths."""
    for block in blocks:
        path = str(block.get("image_path") or "").lower()
        if not path:
            continue
        if path.endswith(_IMAGE_EXTS):
            return "manhwa"
        if path.endswith(_BOOK_EXTS):
            return "book"
    return "book"


def _has_quoted_speech(text: str) -> bool:
    return bool(_DIALOGUE_RE.search(text or ""))


def _gender_cue(text: str) -> Optional[str]:
    """Return ``Female``/``Male`` when the text strongly hints a speaker gender."""
    words = set(_WORD_RE.findall((text or "").lower()))
    if not words:
        return None

    female_score = sum(1 for word in words if word in _FEMALE_CUES)
    male_score = sum(1 for word in words if word in _MALE_CUES)

    if words & _FEMALE_SPEAKER_CUES:
        female_score += 2
    if words & _MALE_SPEAKER_CUES:
        male_score += 2

    if female_score > male_score:
        return "Female"
    if male_score > female_score:
        return "Male"
    return None


def classify_speakers(
    blocks: List[dict],
    mode: str = "auto",
) -> List[dict]:
    """Assign a ``speaker`` and ``emotion`` to every block in place.

    Args:
        blocks: Dialogue blocks containing ``original_text`` and optionally
            ``image_path`` (used to infer the mode when ``mode="auto"``).
        mode: ``"book"``, ``"manhwa"`` or ``"auto"`` (default). In book mode
            unquoted text becomes ``Narrator``; in manhwa mode unquoted text is
            treated as dialogue and gender-classified.

    Returns:
        The same list, with each block's ``speaker`` set to ``Male``,
        ``Female`` or ``Narrator`` and ``emotion`` set to ``Neutral``,
        ``Excited``, ``Angry``, ``Sad``, ``Whisper`` or ``Question``.
    """
    if not blocks:
        return blocks

    resolved = mode if mode in ("book", "manhwa") else _infer_mode(blocks)
    last_dialogue_speaker: Optional[str] = None

    for block in blocks:
        text = block.get("original_text") or block.get("text") or ""
        emotion = detect_emotion(text)

        if resolved == "book" and not _has_quoted_speech(text):
            block["speaker"] = "Narrator"
            block["emotion"] = emotion
            continue

        cue = _gender_cue(text)
        if cue:
            speaker = cue
        elif last_dialogue_speaker == "Female":
            speaker = "Male"
        elif last_dialogue_speaker == "Male":
            speaker = "Female"
        else:
            # First neutral dialogue line: treat as Female so a Female/Male
            # back-and-forth starts naturally.
            speaker = "Female"

        block["speaker"] = speaker
        block["emotion"] = emotion
        last_dialogue_speaker = speaker

    return blocks
