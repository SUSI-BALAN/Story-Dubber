"""FastAPI server for the Tamil Story Dubber.

Exposes extraction, translation, voice preview and rendering endpoints and
serves generated files from ``/output``.
"""

from __future__ import annotations

import mimetypes
import os
import re
import subprocess
import sys
import time
import zipfile
import logging
from typing import Dict, List, Optional
from urllib.parse import parse_qs, quote, unquote, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

logger = logging.getLogger(__name__)

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

import character_manager
import model_manager
import project_manager
import resource_manager
import speaker_classifier
import translator
import tts_engine
import video_maker
from extractors.book_parser import (
    count_book_pages,
    extract_book_blocks,
    extract_book_cover,
)
from extractors.manhwa_ocr import (
    cancel_ocr,
    extract_text_from_images,
    release_ocr_resources,
    reset_ocr_cancellation,
)
from extractors.manhwa_scraper import save_uploaded_panels, scrape_and_extract

_PROJECT_ROOT = os.path.dirname(BASE_DIR)
FRONTEND_DIST = os.path.join(_PROJECT_ROOT, "frontend", "dist")
OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "output")
UPLOAD_DIR = os.path.join(OUTPUT_DIR, "uploads")
AUDIO_DIR = os.path.join(OUTPUT_DIR, "audio")
COVER_DIR = os.path.join(OUTPUT_DIR, "covers")
WORKSPACE_SUBDIRS = ("scraped", "ocr_cache", "audio", "videos", "uploads")
_SERVABLE_WORKSPACES = {os.path.normcase(os.path.abspath(OUTPUT_DIR))}

for directory in (
    OUTPUT_DIR,
    UPLOAD_DIR,
    AUDIO_DIR,
    COVER_DIR,
    *(os.path.join(OUTPUT_DIR, sub) for sub in WORKSPACE_SUBDIRS),
):
    os.makedirs(directory, exist_ok=True)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
BOOK_EXTS = (".pdf", ".epub", ".docx", ".txt")
AUDIO_SAMPLE_EXTS = (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac")

app = FastAPI(title="Tamil Story Dubber API", version="1.0.0")

# Browser (Vite dev server on :5173), pywebview (:8000) and file:///null
# origins all get the same CORS treatment.  A regex is used with credentials
# because a literal "*" is rejected by browsers for credentialed requests.
_LOCAL_ORIGIN_REGEX = r"^(?:https?://[^/]+|file://.*|null)$"

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_origin_regex=_LOCAL_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Disposition",
        "Content-Length",
        "Content-Range",
        "Accept-Ranges",
    ],
    max_age=86400,
)

app.mount("/output", StaticFiles(directory=OUTPUT_DIR), name="output")


class TranslateRequest(BaseModel):
    blocks: List[dict]
    workspace_dir: Optional[str] = None
    engine: Optional[str] = "online"


class GlossaryRequest(BaseModel):
    glossary: Dict[str, str] = {}
    workspace_dir: Optional[str] = None


class CharacterRequest(BaseModel):
    workspace_dir: Optional[str] = None
    character: Optional[Dict] = None
    id: Optional[str] = None
    name: Optional[str] = None
    role: Optional[str] = None
    default_emotion: Optional[str] = None
    pitch: Optional[str] = None
    rate: Optional[str] = None
    engine: Optional[str] = None
    ref_audio_path: Optional[str] = None
    ref_text: Optional[str] = None


class PreviewVoiceRequest(BaseModel):
    text: str
    speaker: str = "Male"
    pitch: Optional[str] = None
    rate: Optional[str] = None
    voice: Optional[str] = None
    emotion: Optional[str] = None
    engine: Optional[str] = "edge-tts"
    ref_audio_path: Optional[str] = None
    ref_text: Optional[str] = None
    gender: Optional[str] = None


class SaveProjectRequest(BaseModel):
    workspace_dir: Optional[str] = None
    # Either pass the whole manifest under ``project`` or the fields directly.
    project: Optional[Dict] = None
    id: Optional[str] = None
    title: Optional[str] = None
    mode: Optional[str] = None
    editor_mode: Optional[str] = None
    source: Optional[str] = None
    blocks: Optional[List[dict]] = None
    outputs: Optional[Dict] = None


class FullVoiceRequest(BaseModel):
    workspace_dir: Optional[str] = None
    project_id: Optional[str] = None
    blocks: Optional[List[dict]] = None
    title: Optional[str] = None
    mode: Optional[str] = None
    editor_mode: Optional[str] = None
    source: Optional[str] = None
    outputs: Optional[Dict] = None
    emotion: Optional[str] = None
    # Low-RAM batches: synthesise this many lines, persist, then continue.
    batch_size: Optional[int] = None
    default_voice_engine: Optional[str] = None
    # Generate only one page (book page-by-page mode) while keeping full order.
    page_number: Optional[int] = None


class PageVoiceRequest(FullVoiceRequest):
    page_number: int


class RenderRequest(BaseModel):
    blocks: List[dict]
    mode: str = "manhwa"
    aspect_ratio: str = "9:16"
    cover_image: Optional[str] = None
    cover_path: Optional[str] = None
    output_name: str = "output"
    workspace_dir: Optional[str] = None
    emotion: Optional[str] = None
    # Subtitle and background-music controls.
    font_size: Optional[str] = "medium"
    font_color: Optional[str] = None
    bgm_mood: Optional[str] = "none"
    bgm_volume: float = 12.0
    # Visual style preset: "default", "tamil_recap" or "shorts_vertical".
    style_preset: Optional[str] = "default"
    # Aliases sent by the current frontend.
    subtitle_size: Optional[str] = None
    subtitle_color: Optional[str] = None
    music_mood: Optional[str] = None
    music_volume: Optional[float] = None
    # Keep silent art panels in the Manhwa sequence (on by default).
    include_silent_panels: bool = True
    # Auto/manual editor mode and silent panel hold duration.
    editor_mode: Optional[str] = "auto"
    silent_duration: Optional[float] = None
    draft: Optional[bool] = False
    default_voice_engine: Optional[str] = None
    # Full-book audiobook mode: static front cover + continuous voice track.
    cover_only: bool = False
    full_voice_path: Optional[str] = None
    burned_subtitles: bool = True


class OpenFolderRequest(BaseModel):
    path: Optional[str] = None
    workspace_dir: Optional[str] = None


def _is_within(path: str, root: str) -> bool:
    try:
        path_norm = os.path.normcase(os.path.abspath(path))
        root_norm = os.path.normcase(os.path.abspath(root))
        return os.path.commonpath([path_norm, root_norm]) == root_norm
    except ValueError:
        return False


def _prepare_workspace(workspace_dir: Optional[str]) -> str:
    """Create and register the selected workspace's structured subfolders."""
    value = str(workspace_dir or "").strip()
    base = (
        os.path.abspath(os.path.expanduser(value))
        if value
        else os.path.abspath(OUTPUT_DIR)
    )
    try:
        os.makedirs(base, exist_ok=True)
        for subfolder in WORKSPACE_SUBDIRS:
            os.makedirs(os.path.join(base, subfolder), exist_ok=True)
    except OSError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not use workspace folder '{base}': {exc}",
        ) from exc
    _SERVABLE_WORKSPACES.add(os.path.normcase(os.path.abspath(base)))
    return base


def _file_url(request: Request, path: str) -> str:
    absolute = os.path.abspath(path)
    base = str(request.base_url).rstrip("/")
    if _is_within(absolute, OUTPUT_DIR):
        rel = os.path.relpath(absolute, OUTPUT_DIR).replace(os.sep, "/")
        return f"{base}/output/{rel}"
    return f"{base}/api/workspace-file?path={quote(absolute)}"


def _workspace_file_url(request: Request, path: str) -> str:
    """Always serve the file through the workspace-file endpoint."""
    absolute = os.path.abspath(path)
    base = str(request.base_url).rstrip("/")
    return f"{base}/api/workspace-file?path={quote(absolute)}"


def _attach_panel_previews(request: Request, blocks: List[dict]) -> List[dict]:
    """Add a ``/api/workspace-file?path=...`` thumbnail URL to each block."""
    for block in blocks:
        image_path = str(block.get("image_path") or "").strip()
        if image_path and os.path.isfile(os.path.abspath(image_path)):
            block["panel_preview_url"] = _workspace_file_url(request, image_path)
        else:
            block["panel_preview_url"] = None
    return blocks


def _resolve_output_urls(request: Request, outputs: Dict) -> Dict:
    """Turn stored output paths into browser URLs while keeping plain URLs."""
    resolved: Dict = {}
    for key, value in (outputs or {}).items():
        text = str(value or "").strip()
        if not text:
            resolved[key] = None
        elif text.lower().startswith(("http://", "https://")):
            resolved[key] = text
        elif os.path.isfile(os.path.abspath(text)):
            resolved[key] = _file_url(request, os.path.abspath(text))
        else:
            resolved[key] = text
    return resolved


def _attach_project_urls(request: Request, project: Dict) -> Dict:
    """Attach preview/audio URLs to a loaded project manifest."""
    blocks = project.get("blocks") or []
    _attach_panel_previews(request, blocks)
    for block in blocks:
        audio_path = str(block.get("audio_path") or "").strip()
        if audio_path and os.path.isfile(os.path.abspath(audio_path)):
            block["audio_url"] = _file_url(request, os.path.abspath(audio_path))
    project["outputs"] = _resolve_output_urls(request, project.get("outputs"))
    return project


def _make_pause_clip(ffmpeg: str, path: str, seconds: float) -> str:
    """Render a short silent MP3 used as a natural pause between lines."""
    video_maker._run_ffmpeg(
        ffmpeg,
        [
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            f"{max(0.05, float(seconds)):.3f}",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "9",
            path,
        ],
        "Generating pause silence",
    )
    return path


def _book_page_number(block: Dict) -> Optional[int]:
    """Best-effort page number for a book block (``page_number`` or ``P0001``)."""
    raw = block.get("page_number")
    if raw not in (None, ""):
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    match = re.match(r"^[Pp](\d+)$", str(block.get("line_id") or "").strip())
    if match:
        return int(match.group(1))
    return None


def _ordered_book_blocks(blocks: List[dict]) -> List[dict]:
    """Keep book pages in exact Page 1 → Page 2 → … order."""
    if not blocks:
        return blocks
    page_numbers = [_book_page_number(block) for block in blocks]
    if not any(number is not None for number in page_numbers):
        return blocks
    indexed = list(enumerate(blocks))
    indexed.sort(
        key=lambda pair: (
            page_numbers[pair[0]] if page_numbers[pair[0]] is not None else 10**9,
            pair[0],
        )
    )
    return [block for _, block in indexed]


def _concat_audio(
    paths: List[str],
    output_path: str,
    speakers: Optional[List[Optional[str]]] = None,
    sentence_pause: float = 0.35,
    paragraph_pause: float = 0.75,
    page_numbers: Optional[List[Optional[int]]] = None,
    page_pause: float = 0.95,
) -> None:
    """Concatenate audio clips into one MP3 with natural pauses between lines.

    A short silence sits between every line, a longer pause when the speaker
    changes, and the longest clean pause when the book page changes.
    """
    ffmpeg = video_maker._find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found on PATH or via imageio-ffmpeg")
    list_path = f"{output_path}.concat.txt"
    short_pause = f"{output_path}.pause_short.mp3"
    long_pause = f"{output_path}.pause_long.mp3"
    page_break_pause = f"{output_path}.pause_page.mp3"
    temp_files = [list_path]
    try:
        if len(paths) > 1:
            _make_pause_clip(ffmpeg, short_pause, sentence_pause)
            _make_pause_clip(ffmpeg, long_pause, paragraph_pause)
            _make_pause_clip(ffmpeg, page_break_pause, page_pause)
            temp_files.extend([short_pause, long_pause, page_break_pause])
        with open(list_path, "w", encoding="utf-8") as handle:
            for index, path in enumerate(paths):
                handle.write(video_maker._concat_entry(path))
                if index >= len(paths) - 1:
                    continue
                prev_speaker = (
                    speakers[index]
                    if speakers and index < len(speakers)
                    else None
                )
                next_speaker = (
                    speakers[index + 1]
                    if speakers and index + 1 < len(speakers)
                    else None
                )
                prev_page = (
                    page_numbers[index]
                    if page_numbers and index < len(page_numbers)
                    else None
                )
                next_page = (
                    page_numbers[index + 1]
                    if page_numbers and index + 1 < len(page_numbers)
                    else None
                )
                if (
                    prev_page is not None
                    and next_page is not None
                    and prev_page != next_page
                ):
                    gap = page_break_pause
                elif (
                    prev_speaker
                    and next_speaker
                    and prev_speaker != next_speaker
                ):
                    gap = long_pause
                else:
                    gap = short_pause
                handle.write(video_maker._concat_entry(gap))
        video_maker._run_ffmpeg(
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
            "Concatenating full chapter voice track",
        )
    finally:
        for temp_path in temp_files:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _ask_directory() -> Optional[str]:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        try:
            root.attributes("-topmost", True)
        except Exception:  # noqa: BLE001
            pass
        selected = filedialog.askdirectory(title="Choose workspace folder")
    finally:
        root.destroy()
    return selected or None


async def _save_upload(upload: UploadFile, dest_dir: str) -> str:
    filename = os.path.basename(upload.filename or "file")
    if not filename or filename in (".", ".."):
        filename = "file"
    dest = os.path.join(dest_dir, filename)
    try:
        data = await upload.read()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Could not read uploaded file '{filename}': {exc}",
        ) from exc
    if not data:
        raise HTTPException(
            status_code=400,
            detail=f"Uploaded file '{filename}' is empty",
        )
    try:
        os.makedirs(dest_dir, exist_ok=True)
        with open(dest, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not save uploaded file '{filename}': {exc}",
        ) from exc
    return dest


def _extract_zip(zip_path: str, dest_dir: str) -> List[str]:
    images: List[str] = []
    try:
        os.makedirs(dest_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path) as archive:
            for member in archive.namelist():
                if member.endswith("/") or not member.lower().endswith(IMAGE_EXTS):
                    continue
                safe_name = os.path.basename(member)
                if not safe_name:
                    continue
                target = os.path.join(dest_dir, safe_name)
                with archive.open(member) as src, open(target, "wb") as out:
                    out.write(src.read())
                images.append(target)
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=400,
            detail=f"'{os.path.basename(zip_path)}' is not a valid ZIP archive",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not extract ZIP archive '{os.path.basename(zip_path)}': {exc}",
        ) from exc
    return images


def _collect_uploaded_images(paths: List[str], dest_dir: str) -> List[str]:
    images: List[str] = []
    for path in paths:
        if path.lower().endswith((".zip", ".cbz")):
            images.extend(_extract_zip(path, dest_dir))
        elif path.lower().endswith(IMAGE_EXTS):
            images.append(path)
    return sorted(images, key=lambda p: os.path.basename(p).lower())


def _resolve_cover_path(value: Optional[str]) -> Optional[str]:
    """Map a stored cover path or ``/output/...`` URL to a local file."""
    if not value:
        return None
    value = str(value).strip()
    if not value:
        return None
    if os.path.isfile(value):
        return value

    normalized = value.replace("\\", "/")
    if "/output/" in normalized:
        rel = normalized.split("/output/", 1)[1]
    elif normalized.startswith("output/"):
        rel = normalized[len("output/"):]
    else:
        rel = os.path.basename(normalized)

    candidate = os.path.join(OUTPUT_DIR, rel)
    return candidate if os.path.isfile(candidate) else value


@app.get("/")
def root():
    index_path = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path)
    return {"status": "ok", "service": "Tamil Story Dubber API"}


@app.get("/api/health")
def health():
    return {"status": "healthy"}


@app.get("/api/system-status")
def system_status():
    """Return GPU/VRAM and RAM details, active model and available engines."""
    return model_manager.system_status()


@app.get("/api/resource-status")
def resource_status():
    """Return enforced resource snapshot: RAM/CPU/VRAM/disk levels and warnings."""
    return _resource_status_dict()


def _resource_status_dict() -> dict:
    snap = resource_manager.get_resource_manager().snapshot(force=True)
    return {
        "ram_total_gb": snap.ram_total_gb,
        "ram_used_gb": snap.ram_used_gb,
        "ram_available_gb": snap.ram_available_gb,
        "ram_percent": snap.ram_percent,
        "ram_level": snap.ram_level,
        "cpu_percent": snap.cpu_percent,
        "vram_total_gb": snap.vram_total_gb,
        "vram_used_gb": snap.vram_used_gb,
        "vram_free_gb": snap.vram_free_gb,
        "vram_level": snap.vram_level,
        "disk_total_gb": snap.disk_total_gb,
        "disk_used_gb": snap.disk_used_gb,
        "disk_free_gb": snap.disk_free_gb,
        "disk_level": snap.disk_level,
        "active_model": snap.active_model,
        "active_device": snap.active_device,
        "warnings": snap.warnings,
        "timestamp": snap.timestamp,
    }


@app.post("/api/free-memory")
def free_memory():
    """Unload cached heavyweight models and release RAM/VRAM on demand."""
    try:
        release_ocr_resources()
    except Exception:  # noqa: BLE001
        pass
    try:
        tts_engine._release_indicf5()
    except Exception:  # noqa: BLE001
        pass
    try:
        translator._release_indictrans2()
    except Exception:  # noqa: BLE001
        pass
    return model_manager.free_memory()


@app.get("/api/glossary")
def get_glossary(workspace_dir: Optional[str] = None):
    workspace = (
        _prepare_workspace(workspace_dir)
        if str(workspace_dir or "").strip()
        else None
    )
    return {
        "workspace_dir": workspace,
        "glossary": translator.load_glossary(workspace),
    }


@app.post("/api/glossary")
def set_glossary(payload: GlossaryRequest):
    workspace = (
        _prepare_workspace(payload.workspace_dir)
        if str(payload.workspace_dir or "").strip()
        else None
    )
    try:
        saved = translator.save_glossary(payload.glossary, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"workspace_dir": workspace, "glossary": saved}


def _workspace_or_none(value: Optional[str]) -> Optional[str]:
    return _prepare_workspace(value) if str(value or "").strip() else None


def _character_from_request(payload: CharacterRequest) -> Dict:
    data: Dict = dict(payload.character or {})
    for field in (
        "id",
        "name",
        "role",
        "default_emotion",
        "pitch",
        "rate",
        "engine",
        "ref_audio_path",
        "ref_text",
    ):
        value = getattr(payload, field, None)
        if value is not None and str(value).strip():
            data[field] = value
    return data


@app.get("/api/characters")
def list_characters(workspace_dir: Optional[str] = None):
    workspace = _workspace_or_none(workspace_dir)
    return {
        "workspace_dir": workspace,
        "characters": character_manager.load_characters(workspace),
    }


@app.post("/api/characters")
def upsert_character(payload: CharacterRequest):
    workspace = _workspace_or_none(payload.workspace_dir)
    data = _character_from_request(payload)
    if not data:
        raise HTTPException(status_code=400, detail="No character data provided")
    try:
        character = character_manager.upsert_character(data, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"workspace_dir": workspace, "character": character}


@app.delete("/api/characters/{character_id}")
def delete_character(character_id: str, workspace_dir: Optional[str] = None):
    workspace = _workspace_or_none(workspace_dir)
    try:
        removed = character_manager.delete_character(character_id, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Character not found")
    return {"workspace_dir": workspace, "deleted": character_id}


@app.post("/api/characters/upload-sample")
async def upload_character_sample(
    request: Request,
    file: UploadFile = File(...),
    workspace_dir: Optional[str] = Form(None),
):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in AUDIO_SAMPLE_EXTS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported audio type '{ext}'. Allowed: "
                f"{', '.join(AUDIO_SAMPLE_EXTS)}"
            ),
        )
    workspace = _prepare_workspace(workspace_dir)
    samples_dir = os.path.join(workspace, "characters", "samples")
    dest = await _save_upload(file, samples_dir)
    return {
        "workspace_dir": workspace,
        "ref_audio_path": dest,
        "ref_audio_url": _file_url(request, dest),
    }


@app.get("/api/workspace-file")
def workspace_file(path: str):
    """Serve a workspace file for both pywebview and external browsers."""
    raw = str(path or "").strip()
    if raw.lower().startswith("file://"):
        raw = unquote(urlparse(raw).path)
        if os.name == "nt" and raw.startswith("/") and len(raw) > 2 and raw[2] == ":":
            raw = raw[1:]
    target = os.path.abspath(os.path.expanduser(raw))
    allowed = any(
        _is_within(target, root) for root in list(_SERVABLE_WORKSPACES)
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="File is outside the workspace")
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="File not found")
    response = FileResponse(target)
    response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    response.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    return response


_DOWNLOAD_MIME = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".srt": "text/plain; charset=utf-8",
    ".vtt": "text/vtt; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json",
}


def _resolve_download_path(value: Optional[str]) -> Optional[str]:
    """Map an absolute path or served URL back to a real local file."""
    text = str(value or "").strip()
    if not text:
        return None

    parsed = urlparse(text)
    if parsed.scheme in ("http", "https"):
        query = parse_qs(parsed.query)
        nested = query.get("path")
        if nested:
            return _resolve_download_path(nested[0])
        text = parsed.path
    elif parsed.scheme == "file":
        text = unquote(parsed.path)
        if os.name == "nt" and text.startswith("/") and len(text) > 2 and text[2] == ":":
            text = text[1:]

    normalized = text.replace("\\", "/")
    for marker in ("/output/", "output/"):
        if marker in normalized:
            rel = normalized.split(marker, 1)[1]
            candidate = os.path.join(OUTPUT_DIR, unquote(rel))
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)

    absolute = os.path.abspath(os.path.expanduser(unquote(text)))
    return absolute if os.path.isfile(absolute) else None


def _content_disposition(filename: str, disposition: str = "attachment") -> str:
    fallback = filename.encode("ascii", "ignore").decode("ascii") or "download"
    fallback = fallback.replace('"', "_")
    if fallback == filename:
        return f'{disposition}; filename="{filename}"'
    return (
        f'{disposition}; filename="{fallback}"; '
        f"filename*=UTF-8''{quote(filename)}"
    )


@app.get("/api/download")
def download_file(path: str):
    """Force a native file download with the correct MIME type and filename."""
    target = _resolve_download_path(path)
    if not target:
        raise HTTPException(status_code=404, detail="File not found")
    if not any(_is_within(target, root) for root in list(_SERVABLE_WORKSPACES)):
        raise HTTPException(status_code=403, detail="File is outside the workspace")

    ext = os.path.splitext(target)[1].lower()
    media_type = _DOWNLOAD_MIME.get(ext) or mimetypes.guess_type(target)[0] or "application/octet-stream"
    response = FileResponse(target, media_type=media_type)
    response.headers["Content-Disposition"] = _content_disposition(os.path.basename(target))
    response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    response.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    return response


@app.post("/api/open-output-folder")
def open_output_folder(payload: OpenFolderRequest):
    """Open the folder that holds the generated files in the OS file manager."""
    folder: Optional[str] = None
    raw_path = str(payload.path or "").strip()
    if raw_path:
        resolved = _resolve_download_path(raw_path)
        if resolved:
            folder = os.path.dirname(resolved)
        else:
            candidate = os.path.abspath(os.path.expanduser(unquote(raw_path)))
            if os.path.isdir(candidate):
                folder = candidate
    if not folder:
        folder = _prepare_workspace(payload.workspace_dir)

    if not any(_is_within(folder, root) for root in list(_SERVABLE_WORKSPACES)):
        raise HTTPException(status_code=403, detail="Folder is outside the workspace")
    if not os.path.isdir(folder):
        raise HTTPException(status_code=404, detail="Folder not found")

    try:
        if os.name == "nt":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"Could not open the output folder: {exc}",
        ) from exc
    return {"opened": folder}


@app.post("/api/select-folder")
async def select_folder():
    try:
        selected = await run_in_threadpool(_ask_directory)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"Could not open the folder picker: {exc}",
        ) from exc
    return {"workspace_dir": selected, "cancelled": not selected}


@app.post("/api/extract/manhwa")
async def extract_manhwa(
    request: Request,
    chapter_url: Optional[str] = Form(None),
    source_language: Optional[str] = Form(None),
    workspace_dir: Optional[str] = Form(None),
    force_refetch: Optional[bool] = Form(False),
    files: Optional[List[UploadFile]] = File(None),
):
    reset_ocr_cancellation()
    workspace = _prepare_workspace(workspace_dir)

    if chapter_url and chapter_url.strip():
        url = chapter_url.strip()
        if not url.lower().startswith(("http://", "https://")):
            raise HTTPException(
                status_code=400,
                detail="chapter_url must start with http:// or https://",
            )
        ocr_job_id = f"ocr-url-{int(time.time() * 1000)}"
        allowed, reason = resource_manager.get_resource_manager().acquire(
            "ocr", ocr_job_id, required_ram_gb=0.5, required_vram_gb=1.0
        )
        if not allowed:
            raise HTTPException(status_code=503, detail=f"OCR rejected: {reason}")
        try:
            try:
                result = await run_in_threadpool(
                    scrape_and_extract,
                    url,
                    source_language,
                    None,
                    workspace,
                    bool(force_refetch),
                    True,
                )
            except HTTPException:
                raise
            except InterruptedError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except MemoryError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to scrape or read chapter '{url}': {exc}",
                ) from exc
        finally:
            resource_manager.get_resource_manager().release("ocr", ocr_job_id)
        blocks = speaker_classifier.classify_speakers(result["blocks"], mode="manhwa")
        await run_in_threadpool(release_ocr_resources)
        _attach_panel_previews(request, blocks)
        return {
            "source": "url",
            "count": len(blocks),
            "cached": bool(result.get("cached")),
            "workspace_dir": workspace,
            "blocks": blocks,
        }

    if not files:
        raise HTTPException(status_code=400, detail="Provide images/ZIP or a chapter_url")

    upload_dir = os.path.join(workspace, "uploads")
    saved = []
    for upload in files:
        saved.append(await _save_upload(upload, upload_dir))

    images = _collect_uploaded_images(saved, upload_dir)
    if not images:
        raise HTTPException(
            status_code=400,
            detail="No valid images found in the uploaded files/ZIP",
        )

    panels = await run_in_threadpool(save_uploaded_panels, images, workspace)
    if not panels:
        raise HTTPException(
            status_code=400,
            detail="No valid images found in the uploaded files/ZIP",
        )

    ocr_job_id = f"ocr-upload-{int(time.time() * 1000)}"
    allowed, reason = resource_manager.get_resource_manager().acquire(
        "ocr", ocr_job_id, required_ram_gb=0.5, required_vram_gb=1.0
    )
    if not allowed:
        raise HTTPException(status_code=503, detail=f"OCR rejected: {reason}")
    try:
        try:
            blocks = await run_in_threadpool(
                extract_text_from_images, panels, source_language
            )
        except HTTPException:
            raise
        except InterruptedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except MemoryError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=500,
                detail=f"OCR failed to read the uploaded images: {exc}",
            ) from exc
    finally:
        resource_manager.get_resource_manager().release("ocr", ocr_job_id)
    await run_in_threadpool(release_ocr_resources)
    blocks = speaker_classifier.classify_speakers(blocks, mode="manhwa")
    _attach_panel_previews(request, blocks)
    return {
        "source": "upload",
        "count": len(blocks),
        "cached": False,
        "workspace_dir": workspace,
        "blocks": blocks,
    }


@app.post("/api/extract/manhwa/cancel")
def cancel_manhwa_ocr():
    """Request cancellation at the next OCR panel boundary."""
    cancel_ocr()
    return {"cancel_requested": True}


@app.post("/api/book-info")
async def book_info(
    file: UploadFile = File(...),
    workspace_dir: Optional[str] = Form(None),
):
    """Report total page count and default granularity for an uploaded book."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in BOOK_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(BOOK_EXTS)}",
        )
    workspace = _prepare_workspace(workspace_dir)
    saved = await _save_upload(file, os.path.join(workspace, "uploads"))
    try:
        total_pages = await run_in_threadpool(count_book_pages, saved)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Could not inspect book '{file.filename}': {exc}",
        ) from exc
    return {
        "source": file.filename,
        "total_pages": int(total_pages),
        "granularity": "page" if ext == ".pdf" else "chunk",
        "workspace_dir": workspace,
    }


@app.post("/api/extract/book")
async def extract_book(
    request: Request,
    file: UploadFile = File(...),
    workspace_dir: Optional[str] = Form(None),
    granularity: Optional[str] = Form(None),
    start_page: Optional[int] = Form(None),
    end_page: Optional[int] = Form(None),
):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in BOOK_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(BOOK_EXTS)}",
        )

    workspace = _prepare_workspace(workspace_dir)
    saved = await _save_upload(file, os.path.join(workspace, "uploads"))
    effective_granularity = (
        str(granularity or "page").strip().lower()
        if ext == ".pdf"
        else "chunk"
    )
    if effective_granularity not in ("page", "chunk"):
        effective_granularity = "page" if ext == ".pdf" else "chunk"

    try:
        total_pages = await run_in_threadpool(count_book_pages, saved)
        blocks = await run_in_threadpool(
            extract_book_blocks,
            saved,
            effective_granularity,
            start_page,
            end_page,
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Failed to parse book '{file.filename}': {exc}",
        ) from exc

    cover_dir = os.path.join(workspace, "covers")
    cover_path = None
    try:
        cover_path = await run_in_threadpool(extract_book_cover, saved, cover_dir)
    except Exception:  # noqa: BLE001 - cover extraction is best-effort
        cover_path = None

    blocks = speaker_classifier.classify_speakers(blocks, mode="book")
    page_numbers = [
        number for number in (_book_page_number(block) for block in blocks)
        if number is not None
    ]
    return {
        "source": file.filename,
        "count": len(blocks),
        "cached": False,
        "workspace_dir": workspace,
        "blocks": blocks,
        "cover_path": cover_path,
        "cover_url": _file_url(request, cover_path) if cover_path else None,
        "granularity": effective_granularity,
        "total_pages": int(total_pages),
        "start_page": min(page_numbers) if page_numbers else None,
        "end_page": max(page_numbers) if page_numbers else None,
    }


@app.post("/api/extract/book-cover")
async def extract_book_cover_route(
    request: Request,
    file: UploadFile = File(...),
    page: int = Form(1),
    workspace_dir: Optional[str] = Form(None),
):
    """Render a chosen page of an uploaded book as the audiobook cover image."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in BOOK_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(BOOK_EXTS)}",
        )
    workspace = _prepare_workspace(workspace_dir)
    saved = await _save_upload(file, os.path.join(workspace, "uploads"))
    cover_dir = os.path.join(workspace, "covers")
    try:
        cover_path = await run_in_threadpool(
            extract_book_cover, saved, cover_dir, page
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Could not extract the cover image: {exc}",
        ) from exc
    if not cover_path or not os.path.isfile(cover_path):
        raise HTTPException(
            status_code=400,
            detail="No cover image could be extracted from that page",
        )
    return {
        "cover_path": cover_path,
        "cover_url": _file_url(request, cover_path),
        "page": max(1, int(page or 1)),
    }


@app.post("/api/upload/cover")
async def upload_cover(request: Request, file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image type '{ext}'. Allowed: {', '.join(IMAGE_EXTS)}",
        )

    dest = await _save_upload(file, COVER_DIR)
    return {
        "cover_path": dest,
        "cover_url": _file_url(request, dest),
    }


def _stamp_translate_metadata(blocks: List[dict]) -> None:
    """Guarantee ``line_id``/``panel_index`` on every translated block.

    The list order is the chapter's line order and is never sorted here, so
    empty and silent-panel marker blocks stay exactly where they were while a
    bulk translation is merged back by ``line_id``.
    """
    for index, block in enumerate(blocks):
        if block.get("line_id") in (None, ""):
            fallback = block.get("id")
            block["line_id"] = (
                fallback if fallback not in (None, "") else index + 1
            )
        if "panel_index" not in block:
            block["panel_index"] = None


@app.post("/api/translate")
async def translate(payload: TranslateRequest):
    if not payload.blocks:
        raise HTTPException(status_code=400, detail="No blocks provided")
    workspace = (
        _prepare_workspace(payload.workspace_dir)
        if str(payload.workspace_dir or "").strip()
        else None
    )
    try:
        translation_job_id = f"translation-{os.getpid()}-{int(time.time() * 1000)}"
        allowed, reason = resource_manager.get_resource_manager().acquire(
            "translation", translation_job_id, required_ram_gb=0.2
        )
        if not allowed:
            raise HTTPException(status_code=503, detail=f"Translation rejected: {reason}")
        try:
            blocks = await run_in_threadpool(
                translator.translate_items,
                payload.blocks,
                workspace_dir=workspace,
                engine=payload.engine or "online",
            )
        finally:
            resource_manager.get_resource_manager().release(
                "translation", translation_job_id
            )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"Translation to Tamil failed: {exc}",
        ) from exc

    _stamp_translate_metadata(blocks)
    translated_count = sum(1 for block in blocks if block.get("translated"))
    return {
        "count": len(blocks),
        "translated_count": translated_count,
        "untranslated_count": len(blocks) - translated_count,
        "workspace_dir": workspace,
        "blocks": blocks,
    }


@app.post("/api/preview-voice")
async def preview_voice(payload: PreviewVoiceRequest, request: Request):
    emotion = payload.emotion or speaker_classifier.detect_emotion(payload.text)
    tts_job_id = f"preview-tts-{os.getpid()}-{int(time.time() * 1000)}"
    allowed, reason = resource_manager.get_resource_manager().acquire(
        "tts", tts_job_id, required_ram_gb=0.2
    )
    if not allowed:
        raise HTTPException(status_code=503, detail=f"Voice preview rejected: {reason}")
    try:
        try:
            result = await run_in_threadpool(
                tts_engine.synthesize_line,
                payload.text,
                payload.speaker,
                payload.pitch,
                payload.rate,
                payload.voice,
                emotion=emotion,
                engine=payload.engine,
                ref_audio_path=payload.ref_audio_path,
                ref_text=payload.ref_text,
                gender=payload.gender,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Voice generation failed: {exc}")
    finally:
        resource_manager.get_resource_manager().release("tts", tts_job_id)

    return {
        "speaker": result["speaker"],
        "gender": result.get("gender"),
        "emotion": result.get("emotion"),
        "duration": result["duration"],
        "audio_url": _file_url(request, result["audio_path"]),
    }


def _apply_character_profiles(blocks: List[dict], workspace: str) -> None:
    """Expand ``character_id`` references into voice/engine preset fields."""
    profiles: Dict[str, Optional[Dict]] = {}
    for block in blocks:
        character_id = str(block.get("character_id") or "").strip()
        if not character_id:
            continue
        if character_id not in profiles:
            profiles[character_id] = character_manager.get_character(
                character_id, workspace
            )
        profile = profiles[character_id]
        if not profile:
            continue
        if profile.get("role"):
            block["speaker"] = profile["role"]
        if not block.get("gender") and profile.get("gender"):
            block["gender"] = profile["gender"]
        if not block.get("engine"):
            block["engine"] = profile.get("engine")
        if not block.get("ref_audio_path"):
            block["ref_audio_path"] = profile.get("ref_audio_path")
        if not block.get("ref_text"):
            block["ref_text"] = profile.get("ref_text")
        if not block.get("pitch") and profile.get("pitch"):
            block["pitch"] = profile["pitch"]
        if not block.get("rate") and profile.get("rate"):
            block["rate"] = profile["rate"]
        if not block.get("emotion") and profile.get("default_emotion"):
            block["emotion"] = profile["default_emotion"]


def _normalize_voice_engine(value: Optional[str]) -> Optional[str]:
    engine = str(value or "").strip().lower().replace("_", "-")
    if engine in ("edge", "edge-tts", "edge-tts-natural"):
        return "edge-tts"
    if engine in ("verba", "verbatts", "verba-tts", "verba-tts-provider"):
        return "verba-tts"
    if engine in ("mms", "mms-tamil", "mms-tamil-offline"):
        return "mms-tamil"
    if engine == "indicf5":
        return "indicf5"
    return None


def _request_voice_engine(value: Optional[str]) -> Optional[str]:
    """Return the canonical engine id carried by render/full-voice requests.

    Both ``verba-tts`` and ``verba_tts`` resolve to ``verba-tts`` so a selected
    Verba voice is never downgraded to ``edge-tts`` at the request boundary.
    """
    canonical = _normalize_voice_engine(value)
    if canonical:
        return canonical
    return str(value or "").strip().lower().replace("_", "-") or None


def _apply_default_voice_engine(blocks: List[dict], default_engine: Optional[str]) -> None:
    engine = _normalize_voice_engine(default_engine)
    if not engine:
        return
    for block in blocks:
        current = _normalize_voice_engine(block.get("engine"))
        block["engine"] = engine
        if current != engine:
            block["audio_path"] = None
            block["audio_url"] = None
            block["duration"] = None


@app.get("/api/render-status")
def render_status():
    """Lightweight export progress snapshot for polling UIs."""
    return video_maker.get_render_status()


@app.post("/api/render-cancel")
def render_cancel():
    """Request cancellation of the active export job."""
    return video_maker.request_render_cancel()


@app.post("/api/render")
async def render(payload: RenderRequest, request: Request):
    if not payload.blocks:
        raise HTTPException(status_code=400, detail="No blocks provided")
    if payload.mode == "book":
        payload.blocks = _ordered_book_blocks(payload.blocks)

    job_id = f"render-{os.getpid()}-{int(time.time() * 1000)}"
    allowed, reason = resource_manager.get_resource_manager().acquire(
        "render", job_id, required_ram_gb=0.5, required_vram_gb=0.0
    )
    if not allowed:
        raise HTTPException(status_code=503, detail=f"Render rejected: {reason}")

    try:
        workspace = _prepare_workspace(payload.workspace_dir)
        audio_dir = os.path.join(workspace, "audio")
        videos_dir = os.path.join(workspace, "videos")

        total_blocks = len(payload.blocks)
        logger.info("Render requested: %d blocks, mode=%s", total_blocks, payload.mode)
        video_maker.begin_prepare(total_blocks)

        if payload.mode == "manhwa":
            checked = 0
            for block in payload.blocks:
                image_path = str(block.get("image_path") or "").strip()
                if not image_path or not os.path.isfile(image_path):
                    message = (
                        f"Panel image missing for block {block.get('id')}: "
                        f"{image_path!r}"
                    )
                    video_maker.abort_prepare(message)
                    raise HTTPException(status_code=400, detail=message)
                checked += 1
                video_maker.set_prepare_progress(
                    checked,
                    total_blocks,
                    f"Checking panels {checked} / {total_blocks}…",
                )

        default_engine = _request_voice_engine(payload.default_voice_engine)
        _apply_character_profiles(payload.blocks, workspace)
        _apply_default_voice_engine(payload.blocks, default_engine)

        if not payload.emotion:
            for block in payload.blocks:
                if not block.get("emotion"):
                    text = block.get("original_text") or block.get("text") or ""
                    block["emotion"] = speaker_classifier.detect_emotion(text)

        def _prep_progress(completed: int, total: int, message: str) -> None:
            video_maker.set_prepare_progress(completed, total, message)

        try:
            audio_results = await run_in_threadpool(
                tts_engine.generate_audio,
                payload.blocks,
                audio_dir,
                emotion_override=payload.emotion,
                default_voice_engine=default_engine,
                progress_callback=_prep_progress,
                parent_job_id=job_id,
            )
        except Exception as exc:  # noqa: BLE001
            video_maker.abort_prepare(f"Audio generation failed: {exc}")
            status_code = (
                503
                if isinstance(exc, RuntimeError)
                and str(exc).startswith("TTS synthesis rejected:")
                else 500
            )
            raise HTTPException(status_code=status_code, detail=f"Audio generation failed: {exc}")

        if not audio_results:
            video_maker.abort_prepare("No speakable text in blocks")
            raise HTTPException(status_code=400, detail="No speakable text in blocks")

        logger.info("Audio ready (%d lines); starting segment render", len(audio_results))
        video_maker.set_prepare_progress(
            len(audio_results),
            max(1, len(audio_results)),
            "Starting segment render…",
        )

        font_size = payload.subtitle_size or payload.font_size or "medium"
        font_color = payload.subtitle_color or payload.font_color
        bgm_mood = payload.music_mood or payload.bgm_mood or "none"
        bgm_volume = (
            payload.music_volume
            if payload.music_volume is not None
            else payload.bgm_volume
        )

        cover_image = payload.cover_image
        if payload.mode == "book":
            cover_image = _resolve_cover_path(payload.cover_path or payload.cover_image)

        cover_only = bool(payload.mode == "book" and payload.cover_only)
        full_voice_track: Optional[str] = None
        if cover_only:
            candidate = str(payload.full_voice_path or "").strip()
            if candidate and os.path.isfile(candidate):
                full_voice_track = candidate
            else:
                clip_paths = [
                    str(item.get("audio_path"))
                    for item in audio_results
                    if item.get("audio_path")
                    and os.path.isfile(str(item.get("audio_path")))
                ]
                if not clip_paths:
                    video_maker.abort_prepare("No speakable audio for cover video")
                    raise HTTPException(
                        status_code=400,
                        detail="No speakable text in blocks",
                    )
                clip_speakers = [
                    item.get("speaker")
                    for item in audio_results
                    if item.get("audio_path")
                    and os.path.isfile(str(item.get("audio_path")))
                ]
                block_by_id = {
                    str(block.get("id")): block for block in payload.blocks
                }
                clip_pages = [
                    _book_page_number(
                        block_by_id.get(str(item.get("id")), {})
                    )
                    for item in audio_results
                    if item.get("audio_path")
                    and os.path.isfile(str(item.get("audio_path")))
                ]
                full_voice_track = os.path.join(audio_dir, "full_voice_track.mp3")
                try:
                    await run_in_threadpool(
                        _concat_audio,
                        clip_paths,
                        full_voice_track,
                        clip_speakers,
                        0.35,
                        0.75,
                        clip_pages,
                    )
                except Exception as exc:  # noqa: BLE001
                    video_maker.abort_prepare(f"Could not build full voice track: {exc}")
                    raise HTTPException(
                        status_code=500,
                        detail=f"Could not build the full voice track: {exc}",
                    ) from exc

        try:
            result = await run_in_threadpool(
                video_maker.render_video,
                payload.blocks,
                audio_results,
                payload.mode,
                payload.aspect_ratio,
                cover_image,
                payload.output_name,
                24,
                0.06,
                font_size,
                font_color,
                bgm_mood,
                bgm_volume,
                output_dir=videos_dir,
                audio_output_dir=audio_dir,
                workspace_dir=workspace,
                include_silent_panels=payload.include_silent_panels,
                editor_mode=payload.editor_mode or "auto",
                silent_duration=payload.silent_duration,
                draft=bool(payload.draft),
                style_preset=payload.style_preset or "default",
                cover_only=cover_only,
                full_voice_path=full_voice_track,
                burned_subtitles=bool(payload.burned_subtitles),
            )
        except video_maker.RenderCancelled as exc:
            raise HTTPException(status_code=409, detail=str(exc) or "Render cancelled")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Rendering failed: {exc}")

        srt_path = result.get("srt_path")
        vtt_path = result.get("vtt_path")
        return {
            "video_url": _file_url(request, result["video_path"]),
            "audio_url": _file_url(request, result["audio_path"]),
            "srt_url": _file_url(request, srt_path) if srt_path else None,
            "vtt_url": _file_url(request, vtt_path) if vtt_path else None,
            "video_path": result["video_path"],
            "audio_path": result["audio_path"],
            "srt_path": srt_path,
            "vtt_path": vtt_path,
            "workspace_dir": workspace,
        }
    finally:
        resource_manager.get_resource_manager().release("render", job_id)


def _project_payload(payload: SaveProjectRequest) -> Dict:
    data: Dict = dict(payload.project or {})
    for field in ("id", "title", "mode", "editor_mode", "source", "outputs"):
        value = getattr(payload, field, None)
        if value is not None and (not isinstance(value, str) or value.strip()):
            data[field] = value
    if payload.blocks is not None:
        data["blocks"] = payload.blocks
    return data


@app.get("/api/panels")
def list_panels(request: Request, workspace_dir: Optional[str] = None):
    """List the scraped panel images for the workspace in reading order."""
    workspace = _prepare_workspace(workspace_dir)
    scraped_dir = os.path.join(workspace, "scraped")
    try:
        names = sorted(os.listdir(scraped_dir))
    except OSError:
        names = []
    panels = []
    for name in names:
        if not name.lower().endswith(IMAGE_EXTS):
            continue
        path = os.path.abspath(os.path.join(scraped_dir, name))
        if not os.path.isfile(path):
            continue
        panels.append(
            {
                "index": len(panels) + 1,
                "name": name,
                "image_path": path,
                "preview_url": _workspace_file_url(request, path),
            }
        )
    return {"workspace_dir": workspace, "panels": panels}


@app.get("/api/projects")
def list_projects(workspace_dir: Optional[str] = None):
    workspace = _prepare_workspace(workspace_dir)
    try:
        projects = project_manager.list_projects(workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"workspace_dir": workspace, "projects": projects}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str, request: Request, workspace_dir: Optional[str] = None):
    workspace = _prepare_workspace(workspace_dir)
    project = project_manager.load_project(project_id, workspace)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _attach_project_urls(request, project)
    return {"workspace_dir": workspace, "project": project}


@app.post("/api/projects/save")
def save_project(payload: SaveProjectRequest):
    workspace = _prepare_workspace(payload.workspace_dir)
    data = _project_payload(payload)
    if not data:
        raise HTTPException(status_code=400, detail="No project data provided")
    try:
        project = project_manager.save_project(data, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"workspace_dir": workspace, "project": project}


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str, workspace_dir: Optional[str] = None):
    workspace = _prepare_workspace(workspace_dir)
    try:
        removed = project_manager.delete_project(project_id, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"workspace_dir": workspace, "deleted": project_id}


@app.post("/api/generate-page-voice")
async def generate_page_voice(payload: PageVoiceRequest, request: Request):
    """Generate voice for one book page and keep the full track in page order."""
    workspace = _prepare_workspace(payload.workspace_dir)

    project: Optional[Dict] = None
    if payload.project_id:
        project = project_manager.load_project(payload.project_id, workspace)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

    data: Dict = dict(project or {})
    for field in ("title", "mode", "editor_mode", "source", "outputs"):
        value = getattr(payload, field, None)
        if value is not None:
            data[field] = value
    if payload.blocks is not None:
        data["blocks"] = payload.blocks
    if not data.get("blocks"):
        raise HTTPException(
            status_code=400,
            detail="Provide blocks or an existing project with translated blocks",
        )
    data["blocks"] = _ordered_book_blocks(data["blocks"])

    default_engine = _request_voice_engine(payload.default_voice_engine)
    _apply_default_voice_engine(data["blocks"], default_engine)
    try:
        project = project_manager.save_project(data, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    project_id = project["id"]
    audio_dir = project_manager.project_audio_dir(project_id, workspace)
    blocks = project["blocks"]
    try:
        page_number = int(payload.page_number)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid page number")

    page_blocks = [
        block for block in blocks if _book_page_number(block) == page_number
    ]
    has_page_numbers = any(_book_page_number(block) is not None for block in blocks)
    if not page_blocks and not has_page_numbers:
        if 1 <= page_number <= len(blocks):
            page_blocks = [blocks[page_number - 1]]
    if not page_blocks:
        raise HTTPException(
            status_code=404, detail=f"Page {page_number} not found in this project"
        )

    _apply_character_profiles(page_blocks, workspace)
    _apply_default_voice_engine(page_blocks, default_engine)
    for block in page_blocks:
        if not block.get("emotion"):
            text = block.get("text") or block.get("tamil_text") or ""
            block["emotion"] = speaker_classifier.detect_emotion(text)

    try:
        results = await run_in_threadpool(
            tts_engine.generate_audio,
            page_blocks,
            audio_dir,
            payload.emotion,
            reuse_existing=False,
            default_voice_engine=default_engine,
        )
    except Exception as exc:  # noqa: BLE001
        status_code = (
            503
            if isinstance(exc, RuntimeError)
            and str(exc).startswith("TTS synthesis rejected:")
            else 500
        )
        raise HTTPException(
            status_code=status_code,
            detail=f"Page voice generation failed: {exc}",
        ) from exc

    block_by_id = {str(block.get("id")): block for block in blocks}
    line_results: List[Dict] = []
    for result in results:
        block = block_by_id.get(str(result.get("id")))
        if not block:
            continue
        audio_path = result["audio_path"]
        block["audio_path"] = audio_path
        block["audio_url"] = _file_url(request, audio_path)
        block["duration"] = result.get("duration")
        line_results.append(
            {
                "id": block.get("id"),
                "page_number": _book_page_number(block),
                "text": result.get("text"),
                "speaker": result.get("speaker"),
                "emotion": result.get("emotion"),
                "duration": result.get("duration"),
                "audio_path": audio_path,
                "audio_url": block["audio_url"],
            }
        )

    try:
        project = project_manager.save_project(project, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    blocks = project["blocks"]

    ordered_blocks = _ordered_book_blocks(blocks)
    available = [
        block
        for block in ordered_blocks
        if block.get("audio_path")
        and os.path.isfile(str(block.get("audio_path")))
    ]
    full_voice_path: Optional[str] = None
    full_voice_url: Optional[str] = None
    total_duration = 0.0
    if available:
        clip_paths = [str(block["audio_path"]) for block in available]
        clip_speakers = [block.get("speaker") for block in available]
        clip_pages = [_book_page_number(block) for block in available]
        full_voice_path = os.path.join(audio_dir, "full_voice_track.mp3")
        try:
            await run_in_threadpool(
                _concat_audio,
                clip_paths,
                full_voice_path,
                clip_speakers,
                0.35,
                0.75,
                clip_pages,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=500,
                detail=f"Could not concatenate full chapter voice track: {exc}",
            ) from exc
        total_duration = round(
            sum(float(block.get("duration") or 0.0) for block in available), 3
        )
        if not total_duration:
            total_duration = tts_engine._get_audio_duration(full_voice_path)
        full_voice_url = _file_url(request, full_voice_path)
        outputs = dict(project.get("outputs") or {})
        outputs["full_voice_url"] = full_voice_url
        project["outputs"] = outputs
        project["full_voice_path"] = full_voice_path
        project["full_voice_duration"] = total_duration
        try:
            project = project_manager.save_project(project, workspace)
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    _attach_project_urls(request, project)
    return {
        "project_id": project_id,
        "workspace_dir": workspace,
        "page_number": page_number,
        "count": len(line_results),
        "lines": line_results,
        "audio_urls": [line["audio_url"] for line in line_results],
        "full_voice_url": full_voice_url,
        "full_voice_path": full_voice_path,
        "total_duration": total_duration,
        "blocks": project["blocks"],
        "outputs": project["outputs"],
    }


@app.post("/api/generate-full-voice")
async def generate_full_voice(payload: FullVoiceRequest, request: Request):
    workspace = _prepare_workspace(payload.workspace_dir)

    project: Optional[Dict] = None
    if payload.project_id:
        project = project_manager.load_project(payload.project_id, workspace)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

    data: Dict = dict(project or {})
    for field in ("title", "mode", "editor_mode", "source", "outputs"):
        value = getattr(payload, field, None)
        if value is not None:
            data[field] = value
    if payload.blocks is not None:
        data["blocks"] = payload.blocks

    if not data.get("blocks"):
        raise HTTPException(
            status_code=400,
            detail="Provide blocks or an existing project with translated blocks",
        )
    data["blocks"] = _ordered_book_blocks(data["blocks"])

    default_engine = _request_voice_engine(payload.default_voice_engine)
    _apply_default_voice_engine(data["blocks"], default_engine)

    try:
        project = project_manager.save_project(data, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    project_id = project["id"]
    audio_dir = project_manager.project_audio_dir(project_id, workspace)
    blocks = project["blocks"]

    _apply_character_profiles(blocks, workspace)
    _apply_default_voice_engine(blocks, default_engine)
    for block in blocks:
        if not block.get("emotion"):
            text = block.get("text") or block.get("tamil_text") or ""
            block["emotion"] = speaker_classifier.detect_emotion(text)

    batch_size = payload.batch_size or 8
    try:
        batch_size = max(1, min(int(batch_size), 32))
    except (TypeError, ValueError):
        batch_size = 8

    line_results: List[Dict] = []
    for start in range(0, len(blocks), batch_size):
        batch = blocks[start:start + batch_size]
        try:
            results = await run_in_threadpool(
                tts_engine.generate_audio,
                batch,
                audio_dir,
                payload.emotion,
                reuse_existing=False,
                default_voice_engine=default_engine,
            )
        except Exception as exc:  # noqa: BLE001
            status_code = (
                503
                if isinstance(exc, RuntimeError)
                and str(exc).startswith("TTS synthesis rejected:")
                else 500
            )
            raise HTTPException(
                status_code=status_code,
                detail=f"Full chapter voice generation failed: {exc}",
            ) from exc

        by_id = {str(result.get("id")): result for result in results}
        for block in batch:
            result = by_id.get(str(block.get("id")))
            if not result:
                continue
            audio_path = result["audio_path"]
            block["audio_path"] = audio_path
            block["audio_url"] = _file_url(request, audio_path)
            block["duration"] = result.get("duration")
            line_results.append(
                {
                    "id": block.get("id"),
                    "page_number": _book_page_number(block),
                    "text": result.get("text"),
                    "speaker": result.get("speaker"),
                    "emotion": result.get("emotion"),
                    "duration": result.get("duration"),
                    "audio_path": audio_path,
                    "audio_url": block["audio_url"],
                }
            )

        # Persist after every batch so partial progress survives a crash.
        try:
            project = project_manager.save_project(project, workspace)
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        blocks = project["blocks"]

    clip_paths = [
        line["audio_path"]
        for line in line_results
        if line.get("audio_path") and os.path.isfile(line["audio_path"])
    ]
    if not clip_paths:
        raise HTTPException(status_code=400, detail="No speakable text in blocks")
    clip_speakers = [
        line.get("speaker")
        for line in line_results
        if line.get("audio_path") and os.path.isfile(line["audio_path"])
    ]
    clip_pages = [
        line.get("page_number")
        for line in line_results
        if line.get("audio_path") and os.path.isfile(line["audio_path"])
    ]

    full_voice_path = os.path.join(audio_dir, "full_voice_track.mp3")
    try:
        await run_in_threadpool(
            _concat_audio,
            clip_paths,
            full_voice_path,
            clip_speakers,
            0.35,
            0.75,
            clip_pages,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"Could not concatenate full chapter voice track: {exc}",
        ) from exc

    total_duration = round(
        sum(float(line.get("duration") or 0.0) for line in line_results), 3
    )
    if not total_duration:
        total_duration = tts_engine._get_audio_duration(full_voice_path)

    full_voice_url = _file_url(request, full_voice_path)
    outputs = dict(project.get("outputs") or {})
    outputs["full_voice_url"] = full_voice_url
    project["outputs"] = outputs
    project["full_voice_path"] = full_voice_path
    project["full_voice_duration"] = total_duration
    try:
        project = project_manager.save_project(project, workspace)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    _attach_project_urls(request, project)
    return {
        "project_id": project_id,
        "workspace_dir": workspace,
        "count": len(line_results),
        "lines": line_results,
        "audio_urls": [line["audio_url"] for line in line_results],
        "full_voice_url": full_voice_url,
        "full_voice_path": full_voice_path,
        "total_duration": total_duration,
        "blocks": project["blocks"],
        "outputs": project["outputs"],
    }


if os.path.isfile(os.path.join(FRONTEND_DIST, "index.html")):
    # Serve the built UI from :8000 for both pywebview and plain browsers.
    # Keep this catch-all mount last so API and documentation routes win.
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
