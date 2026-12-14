"""FastAPI server for the Tamil Story Dubber.

Exposes extraction, translation, voice preview and rendering endpoints and
serves generated files from ``/output``.
"""

from __future__ import annotations

import os
import sys
import zipfile
from typing import List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

import speaker_classifier
import translator
import tts_engine
import video_maker
from extractors.book_parser import extract_book_blocks
from extractors.manhwa_ocr import extract_text_from_images
from extractors.manhwa_scraper import scrape_and_extract

_PROJECT_ROOT = os.path.dirname(BASE_DIR)
OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "output")
UPLOAD_DIR = os.path.join(OUTPUT_DIR, "uploads")
AUDIO_DIR = os.path.join(OUTPUT_DIR, "audio")
COVER_DIR = os.path.join(OUTPUT_DIR, "covers")

for directory in (OUTPUT_DIR, UPLOAD_DIR, AUDIO_DIR, COVER_DIR):
    os.makedirs(directory, exist_ok=True)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
BOOK_EXTS = (".pdf", ".epub", ".docx", ".txt")

app = FastAPI(title="Tamil Story Dubber API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/output", StaticFiles(directory=OUTPUT_DIR), name="output")


class TranslateRequest(BaseModel):
    blocks: List[dict]


class PreviewVoiceRequest(BaseModel):
    text: str
    speaker: str = "Male"
    pitch: Optional[str] = None
    rate: Optional[str] = None
    voice: Optional[str] = None


class RenderRequest(BaseModel):
    blocks: List[dict]
    mode: str = "manhwa"
    aspect_ratio: str = "9:16"
    cover_image: Optional[str] = None
    cover_path: Optional[str] = None
    output_name: str = "output"
    # Subtitle and background-music controls.
    font_size: Optional[str] = "medium"
    font_color: Optional[str] = "white"
    bgm_mood: Optional[str] = "none"
    bgm_volume: float = 12.0
    # Aliases sent by the current frontend.
    subtitle_size: Optional[str] = None
    subtitle_color: Optional[str] = None
    music_mood: Optional[str] = None
    music_volume: Optional[float] = None


def _file_url(request: Request, path: str) -> str:
    rel = os.path.relpath(path, OUTPUT_DIR).replace(os.sep, "/")
    base = str(request.base_url).rstrip("/")
    return f"{base}/output/{rel}"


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
        if path.lower().endswith(".zip"):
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
    return {"status": "ok", "service": "Tamil Story Dubber API"}


@app.get("/api/health")
def health():
    return {"status": "healthy"}


@app.post("/api/extract/manhwa")
async def extract_manhwa(
    chapter_url: Optional[str] = Form(None),
    source_language: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
):
    if chapter_url and chapter_url.strip():
        url = chapter_url.strip()
        if not url.lower().startswith(("http://", "https://")):
            raise HTTPException(
                status_code=400,
                detail="chapter_url must start with http:// or https://",
            )
        try:
            blocks = await run_in_threadpool(
                scrape_and_extract, url, source_language
            )
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=500,
                detail=f"Failed to scrape or read chapter '{url}': {exc}",
            ) from exc
        blocks = speaker_classifier.classify_speakers(blocks, mode="manhwa")
        return {"source": "url", "count": len(blocks), "blocks": blocks}

    if not files:
        raise HTTPException(status_code=400, detail="Provide images/ZIP or a chapter_url")

    saved = []
    for upload in files:
        saved.append(await _save_upload(upload, UPLOAD_DIR))

    images = _collect_uploaded_images(saved, UPLOAD_DIR)
    if not images:
        raise HTTPException(
            status_code=400,
            detail="No valid images found in the uploaded files/ZIP",
        )

    try:
        blocks = await run_in_threadpool(
            extract_text_from_images, images, source_language
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"OCR failed to read the uploaded images: {exc}",
        ) from exc
    blocks = speaker_classifier.classify_speakers(blocks, mode="manhwa")
    return {"source": "upload", "count": len(blocks), "blocks": blocks}


@app.post("/api/extract/book")
async def extract_book(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in BOOK_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(BOOK_EXTS)}",
        )

    saved = await _save_upload(file, UPLOAD_DIR)
    try:
        blocks = await run_in_threadpool(extract_book_blocks, saved)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Failed to parse book '{file.filename}': {exc}",
        ) from exc

    blocks = speaker_classifier.classify_speakers(blocks, mode="book")
    return {"source": file.filename, "count": len(blocks), "blocks": blocks}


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


@app.post("/api/translate")
async def translate(payload: TranslateRequest):
    if not payload.blocks:
        raise HTTPException(status_code=400, detail="No blocks provided")
    try:
        blocks = await run_in_threadpool(translator.translate_items, payload.blocks)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"Translation to Tamil failed: {exc}",
        ) from exc

    translated_count = sum(1 for block in blocks if block.get("translated"))
    return {
        "count": len(blocks),
        "translated_count": translated_count,
        "untranslated_count": len(blocks) - translated_count,
        "blocks": blocks,
    }


@app.post("/api/preview-voice")
async def preview_voice(payload: PreviewVoiceRequest, request: Request):
    try:
        result = await run_in_threadpool(
            tts_engine.synthesize_line,
            payload.text,
            payload.speaker,
            payload.pitch,
            payload.rate,
            payload.voice,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Voice generation failed: {exc}")

    return {
        "speaker": result["speaker"],
        "duration": result["duration"],
        "audio_url": _file_url(request, result["audio_path"]),
    }


@app.post("/api/render")
async def render(payload: RenderRequest, request: Request):
    if not payload.blocks:
        raise HTTPException(status_code=400, detail="No blocks provided")

    try:
        audio_results = await run_in_threadpool(tts_engine.generate_audio, payload.blocks)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Audio generation failed: {exc}")

    if not audio_results:
        raise HTTPException(status_code=400, detail="No speakable text in blocks")

    font_size = payload.subtitle_size or payload.font_size or "medium"
    font_color = payload.subtitle_color or payload.font_color or "white"
    bgm_mood = payload.music_mood or payload.bgm_mood or "none"
    bgm_volume = (
        payload.music_volume
        if payload.music_volume is not None
        else payload.bgm_volume
    )

    # Book-mode covers may arrive as an uploaded cover_path or a legacy
    # cover_image value; either may be a local path or a /output/... URL.
    cover_image = payload.cover_image
    if payload.mode == "book":
        cover_image = _resolve_cover_path(payload.cover_path or payload.cover_image)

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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Rendering failed: {exc}")

    return {
        "video_url": _file_url(request, result["video_path"]),
        "audio_url": _file_url(request, result["audio_path"]),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
