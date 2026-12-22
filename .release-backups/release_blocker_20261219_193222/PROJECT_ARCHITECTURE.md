# Project Architecture

This document records the repository structure observed during Phase 1. It describes implemented modules, not a guarantee that every feature has passed runtime validation.

## Runtime shape

```text
React/Vite frontend (frontend/src/App.jsx)
          | HTTP / JSON / multipart
          v
FastAPI backend (backend/main.py, port 8000)
  | extractors       | translation / TTS / character and model managers
  | project manager  | resource manager
  v
output/ workspaces, project manifests, generated audio and video
          |
          v
FFmpeg / ffprobe-compatible probing and pywebview desktop shell
```

The desktop shell in `desktop_app.py` launches the backend and opens the local web UI. `start.bat`, `launch_desktop.bat`, and `launch_browser.bat` are repository launch entry points. The frontend runs under Vite in development and `backend/main.py` serves `frontend/dist` when that build exists.

## Backend modules

| Module | Observed responsibility |
|---|---|
| `backend/main.py` | FastAPI app, CORS, output serving, input validation, extraction/translation/TTS/render/project APIs, job state, workspace paths. |
| `backend/resource_manager.py` | Resource snapshots and admission/release coordination for heavy jobs. |
| `backend/model_manager.py` | Lazy model lifecycle, CUDA availability and memory reporting, device selection, model cleanup. |
| `backend/extractors/manhwa_scraper.py` | Chapter URL scraping and uploaded panel storage, including site-specific parsing and cache persistence. |
| `backend/extractors/manhwa_ocr.py` | EasyOCR readers, image preparation, text detection and cancellation/resource checks. |
| `backend/extractors/panel_splitter.py` | Image/panel splitting helpers. |
| `backend/extractors/book_parser.py` | PDF, EPUB, DOCX, and TXT extraction into blocks. |
| `backend/translator.py` | Translation providers, caching, local-provider hooks, and batch translation. |
| `backend/tts_engine.py` | Voice synthesis, previews, optional local engines, audio validation/probing and conversion. |
| `backend/video_maker.py` | FFmpeg discovery, segment and final video rendering, render progress/cancellation helpers. |
| `backend/character_manager.py` | Character profile persistence and lookup. |
| `backend/speaker_classifier.py` | Speaker/emotion classification helpers. |
| `backend/project_manager.py` | Project manifest persistence, project paths, load/list/delete and media directories. |

The app creates an `output/` hierarchy at import/startup. Workspaces use `scraped`, `ocr_cache`, `audio`, `videos`, and `uploads` subdirectories. Project data is persisted through JSON manifests; no database module or schema was found in the repository.

## API surface observed

Routes registered in `backend/main.py` include `/api/health`, `/api/system-status`, `/api/resource-status`, `/api/free-memory`, `/api/glossary`, `/api/characters`, `/api/workspace-file`, `/api/select-folder`, `/api/extract/manhwa`, `/api/extract/manhwa/cancel`, `/api/extract/book`, `/api/upload/cover`, `/api/translate`, `/api/preview-voice`, `/api/render-status`, `/api/render-cancel`, `/api/render`, `/api/panels`, `/api/projects`, and `/api/generate-full-voice`. Readiness, status, extraction cancellation, translation, voice, render, and project routes received runtime coverage; other request/error variants remain unverified.

## Frontend and desktop

The frontend is a single React application currently centered in `frontend/src/App.jsx`, with shared styles in `frontend/src/styles.css`. It polls system/resource status and render status, and calls the backend endpoints directly with `fetch`. `frontend/package.json` provides Vite development, build, and preview scripts; no lint or test script is configured there.

The desktop shell uses pywebview and Python subprocess handling. Exact single-instance, startup, shutdown, and child-process behavior requires the desktop phase; no conclusion about orphan-free operation is made here.

## Dependencies and execution

Python dependencies are listed in `backend/requirements.txt`; optional local translation and TTS packages are commented as optional. `playwright` appears twice in the requirements file. Frontend dependency versions are declared in `frontend/package.json` and locked in `frontend/package-lock.json`. FFmpeg is located from PATH with an `imageio-ffmpeg` fallback in rendering/audio code.

## Known validation boundary

Phase 1 was read-only apart from this document and `FEATURE_INVENTORY.md`. Later phases made narrow repairs and ran bounded OCR, translation, TTS, and rendering checks. See `TEST_RESULTS.md` for measured evidence and remaining validation limits.
