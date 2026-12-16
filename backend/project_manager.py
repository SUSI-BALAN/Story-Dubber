"""Persistent project storage for the Tamil Story Dubber.

Each project lives in ``<workspace_dir>/projects/<project_id>/`` with
structured ``scraped/``, ``audio/`` and ``videos/`` subfolders plus a
``project.json`` manifest. The manifest keeps the full editable state of a
chapter (blocks, translated scripts, manual timeline edits and output URLs) so
a session can be closed and resumed without re-running OCR, translation or
voice generation.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

MODES = ("manhwa", "book")
EDITOR_MODES = ("auto", "manual")
PROJECT_SUBDIRS = ("scraped", "audio", "videos")
PROJECT_FILENAME = "project.json"
PROJECTS_DIRNAME = "projects"

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BLOCK_FIELDS = (
    "id",
    "text",
    "tamil_text",
    "speaker",
    "emotion",
    "pitch",
    "rate",
    "engine",
    "character_id",
    "image_path",
    "panel_index",
    "bbox",
    "center_x",
    "center_y",
    "custom_duration",
    "zoom_preset",
    "audio_path",
    "audio_url",
)

OUTPUT_FIELDS = ("mp4_url", "mp3_url", "srt_url", "vtt_url", "full_voice_url")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _workspace_root(workspace_dir: Optional[str]) -> str:
    value = str(workspace_dir or "").strip()
    if value:
        return os.path.abspath(os.path.expanduser(value))
    return os.path.join(_PROJECT_ROOT, "output")


def projects_root(workspace_dir: Optional[str] = None) -> str:
    """Return (and create) the ``projects/`` root for a workspace."""
    root = os.path.join(_workspace_root(workspace_dir), PROJECTS_DIRNAME)
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(f"Could not create projects folder '{root}': {exc}") from exc
    return root


def _safe_project_id(project_id) -> str:
    value = str(project_id or "").strip()
    value = os.path.basename(value.replace("\\", "/"))
    if not value or value in (".", ".."):
        raise ValueError("A valid project_id is required")
    return value


def project_dir(project_id: str, workspace_dir: Optional[str] = None) -> str:
    """Return the absolute folder for a project (not created here)."""
    safe = _safe_project_id(project_id)
    return os.path.join(projects_root(workspace_dir), safe)


def project_audio_dir(project_id: str, workspace_dir: Optional[str] = None) -> str:
    folder = os.path.join(project_dir(project_id, workspace_dir), "audio")
    os.makedirs(folder, exist_ok=True)
    return folder


def _optional_text(value) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


def _normalize_mode(value) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in MODES else "manhwa"


def _normalize_editor_mode(value) -> str:
    editor_mode = str(value or "").strip().lower()
    return editor_mode if editor_mode in EDITOR_MODES else "auto"


def _normalize_block(block: Dict, index: int) -> Dict[str, object]:
    block = block if isinstance(block, dict) else {}
    block_id = block.get("id")
    if block_id is None or str(block_id).strip() == "":
        block_id = index + 1
    else:
        try:
            int(block_id)
        except (TypeError, ValueError):
            # TTS names clips from integer ids, so keep ids synthesizable.
            block_id = index + 1
    normalized = {
        "id": block_id,
        "text": str(block.get("text") or block.get("original_text") or ""),
        "tamil_text": str(block.get("tamil_text") or ""),
        "speaker": str(block.get("speaker") or "Narrator"),
        "emotion": str(block.get("emotion") or ""),
        "pitch": str(block.get("pitch") or ""),
        "rate": str(block.get("rate") or ""),
        "engine": str(block.get("engine") or ""),
        "character_id": _optional_text(block.get("character_id")),
        "image_path": _optional_text(block.get("image_path")),
        "panel_index": block.get("panel_index"),
        "bbox": block.get("bbox"),
        "center_x": block.get("center_x"),
        "center_y": block.get("center_y"),
        "custom_duration": block.get("custom_duration"),
        "zoom_preset": _optional_text(block.get("zoom_preset")),
        "audio_path": _optional_text(block.get("audio_path")),
        "audio_url": _optional_text(block.get("audio_url")),
    }
    # Preserve extra JSON-serializable fields (e.g. ref_audio_path, translated)
    # so no editor state is lost when a project round-trips through disk.
    for key, value in block.items():
        if key in normalized:
            continue
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            continue
        normalized[key] = value
    return normalized


def _normalize_outputs(outputs) -> Dict[str, Optional[str]]:
    outputs = outputs if isinstance(outputs, dict) else {}
    return {field: _optional_text(outputs.get(field)) for field in OUTPUT_FIELDS}


def _normalize_project(data: Dict, existing: Optional[Dict] = None) -> Dict:
    data = data if isinstance(data, dict) else {}
    existing = existing if isinstance(existing, dict) else {}

    project_id = (
        _optional_text(data.get("id"))
        or _optional_text(existing.get("id"))
        or uuid.uuid4().hex[:12]
    )
    created_at = (
        _optional_text(existing.get("created_at"))
        or _optional_text(data.get("created_at"))
        or _now()
    )
    blocks = data.get("blocks")
    if not isinstance(blocks, list):
        blocks = existing.get("blocks") if isinstance(existing.get("blocks"), list) else []

    outputs = data.get("outputs")
    if not isinstance(outputs, dict):
        outputs = existing.get("outputs")

    return {
        "id": project_id,
        "title": (
            _optional_text(data.get("title"))
            or _optional_text(existing.get("title"))
            or "Untitled Project"
        ),
        "mode": _normalize_mode(
            data.get("mode", existing.get("mode"))
        ),
        "editor_mode": _normalize_editor_mode(
            data.get("editor_mode", existing.get("editor_mode"))
        ),
        "source": str(data.get("source") or existing.get("source") or ""),
        "created_at": created_at,
        "updated_at": _now(),
        "blocks": [
            _normalize_block(block, index)
            for index, block in enumerate(blocks)
            if isinstance(block, dict)
        ],
        "outputs": _normalize_outputs(outputs),
    }


def _manifest_path(project_id: str, workspace_dir: Optional[str]) -> str:
    return os.path.join(project_dir(project_id, workspace_dir), PROJECT_FILENAME)


def _read_manifest(path: str) -> Optional[Dict]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _atomic_write(path: str, data: Dict) -> None:
    temp_path = f"{path}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    except (OSError, TypeError, ValueError) as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass
        raise RuntimeError(f"Could not save project: {exc}") from exc


def save_project(data: Dict, workspace_dir: Optional[str] = None) -> Dict:
    """Create or update a project and return the normalized manifest."""
    incoming = data if isinstance(data, dict) else {}
    requested_id = _optional_text(incoming.get("id"))
    existing = None
    if requested_id:
        existing = load_project(requested_id, workspace_dir)
    elif not requested_id:
        requested_id = uuid.uuid4().hex[:12]

    project = _normalize_project({**incoming, "id": requested_id}, existing)

    folder = project_dir(project["id"], workspace_dir)
    try:
        for subfolder in PROJECT_SUBDIRS:
            os.makedirs(os.path.join(folder, subfolder), exist_ok=True)
    except OSError as exc:
        raise RuntimeError(f"Could not create project folder '{folder}': {exc}") from exc

    _atomic_write(os.path.join(folder, PROJECT_FILENAME), project)
    return project


def load_project(project_id: str, workspace_dir: Optional[str] = None) -> Optional[Dict]:
    """Load a project manifest by id, or ``None`` when it does not exist."""
    try:
        path = _manifest_path(project_id, workspace_dir)
    except ValueError:
        return None
    data = _read_manifest(path)
    if not data:
        return None
    return _normalize_project({**data, "id": data.get("id") or project_id})


def list_projects(workspace_dir: Optional[str] = None) -> List[Dict]:
    """Return manifest summaries for every saved project, newest first."""
    root = projects_root(workspace_dir)
    summaries: List[Dict] = []
    try:
        entries = os.listdir(root)
    except OSError:
        return summaries

    for entry in entries:
        folder = os.path.join(root, entry)
        if not os.path.isdir(folder):
            continue
        manifest = _read_manifest(os.path.join(folder, PROJECT_FILENAME))
        if not manifest:
            continue
        project = _normalize_project({**manifest, "id": manifest.get("id") or entry})
        summaries.append(
            {
                "id": project["id"],
                "title": project["title"],
                "mode": project["mode"],
                "editor_mode": project["editor_mode"],
                "source": project["source"],
                "created_at": project["created_at"],
                "updated_at": project["updated_at"],
                "block_count": len(project["blocks"]),
                "outputs": project["outputs"],
            }
        )

    summaries.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
    return summaries


def delete_project(project_id: str, workspace_dir: Optional[str] = None) -> bool:
    """Delete a project folder entirely; returns ``True`` when removed."""
    try:
        folder = project_dir(project_id, workspace_dir)
    except ValueError:
        return False
    if not os.path.isdir(folder):
        return False
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        raise RuntimeError(f"Could not delete project: {exc}") from exc
    return True
