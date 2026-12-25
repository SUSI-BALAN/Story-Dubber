"""Reusable character voice profiles stored per workspace.

Each workspace keeps its own ``characters.json`` list so a project's cast can be
reused across chapters. Profiles optionally carry a reference audio clip
(``ref_audio_path``) and its transcript (``ref_text``) used by the experimental
IndicF5 voice-cloning engine; everything else maps onto the existing edge-tts
presets. This module is pure data handling (no torch / TTS imports) so it stays
cheap to import inside the FastAPI app and the desktop window.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Dict, List, Optional

ROLES = ("Male", "Deep Male", "Female", "Narrator")
ENGINES = ("edge-tts", "indicf5", "verba-tts")
CHARACTERS_FILENAME = "characters.json"

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _characters_path(workspace_dir: Optional[str]) -> str:
    value = str(workspace_dir or "").strip()
    if value:
        base = os.path.abspath(os.path.expanduser(value))
        return os.path.join(base, CHARACTERS_FILENAME)
    return os.path.join(_PROJECT_ROOT, "output", CHARACTERS_FILENAME)


def _normalize_role(value) -> str:
    role = str(value or "").strip()
    return role if role in ROLES else "Male"


def _normalize_engine(value) -> str:
    engine = str(value or "").strip().lower().replace("_", "-")
    if engine in ("verba", "verbatts"):
        engine = "verba-tts"
    return engine if engine in ENGINES else "edge-tts"


def _normalize_gender(value) -> str:
    gender = str(value or "").strip().lower()
    if gender in ("female", "f", "woman", "girl"):
        return "female"
    return "male"


def _optional_text(value) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def _normalize_character(
    character: Dict,
    character_id: Optional[str] = None,
) -> Dict[str, object]:
    character = character if isinstance(character, dict) else {}
    new_id = (
        str(character.get("id") or "").strip()
        or str(character_id or "").strip()
        or uuid.uuid4().hex[:12]
    )
    role = _normalize_role(character.get("role"))
    aliases = character.get("aliases")
    aliases = aliases.split(",") if isinstance(aliases, str) else aliases
    aliases = aliases if isinstance(aliases, list) else []
    gender_value = character.get("gender")
    gender = (
        _normalize_gender(gender_value)
        if gender_value
        else ("female" if role == "Female" else "male")
    )
    return {
        "id": new_id,
        "name": str(character.get("name") or "").strip() or new_id,
        "aliases": list(dict.fromkeys(alias.strip()[:100] for alias in aliases[:20]
                                      if isinstance(alias, str) and alias.strip())),
        "pronunciation": (_optional_text(character.get("pronunciation")) or "")[:100],
        "role": role,
        "gender": gender,
        "default_emotion": str(character.get("default_emotion") or "Neutral").strip()
        or "Neutral",
        "pitch": str(character.get("pitch") or "").strip(),
        "rate": str(character.get("rate") or "").strip(),
        "engine": _normalize_engine(character.get("engine")),
        "ref_audio_path": _optional_text(character.get("ref_audio_path")),
        "ref_text": _optional_text(character.get("ref_text")),
    }


def load_characters(workspace_dir: Optional[str] = None) -> List[Dict[str, object]]:
    """Return the workspace's character profiles (empty list when absent)."""
    path = _characters_path(workspace_dir)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return []
    if isinstance(data, dict):
        data = data.get("characters", [])
    if not isinstance(data, list):
        return []
    return [_normalize_character(item) for item in data if isinstance(item, dict)]


def _save_characters(
    characters: List[Dict[str, object]],
    workspace_dir: Optional[str],
) -> None:
    path = _characters_path(workspace_dir)
    temp_path = f"{path}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(characters, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    except (OSError, TypeError, ValueError) as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass
        raise RuntimeError(f"Could not save characters: {exc}") from exc


def upsert_character(
    character: Dict,
    workspace_dir: Optional[str] = None,
) -> Dict[str, object]:
    """Insert or update a character profile by ``id`` and return it."""
    characters = load_characters(workspace_dir)
    incoming_id = str((character or {}).get("id") or "").strip()
    normalized = _normalize_character(character or {}, incoming_id or None)

    for index, existing in enumerate(characters):
        if existing.get("id") == normalized["id"]:
            normalized = _normalize_character({**existing, **character}, incoming_id)
            characters[index] = normalized
            _save_characters(characters, workspace_dir)
            return normalized

    characters.append(normalized)
    _save_characters(characters, workspace_dir)
    return normalized


def delete_character(
    character_id: str,
    workspace_dir: Optional[str] = None,
) -> bool:
    """Delete a character by id; returns ``True`` when something was removed."""
    target = str(character_id or "").strip()
    if not target:
        return False
    characters = load_characters(workspace_dir)
    remaining = [item for item in characters if item.get("id") != target]
    if len(remaining) == len(characters):
        return False
    _save_characters(remaining, workspace_dir)
    return True


def get_character(
    character_id: str,
    workspace_dir: Optional[str] = None,
) -> Optional[Dict[str, object]]:
    target = str(character_id or "").strip()
    if not target:
        return None
    for item in load_characters(workspace_dir):
        if item.get("id") == target:
            return item
    return None
