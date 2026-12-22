# Feature Inventory

Inventory based on repository source inspection. “Present” means code paths and UI/API references exist; it does not mean runtime acceptance has passed.

| Area | Status from source inspection | Evidence / open validation |
|---|---|---|
| Manhwa image uploads and chapter URL import | Present | `/api/extract/manhwa`, scraper and upload helpers; ZIP/CBZ import verified (`.cbz` treated as ZIP). |
| Panel extraction and ordering | Present | Scraper, panel splitter, OCR block/panel metadata; ordering and preservation need fixture checks. |
| OCR | Present | EasyOCR integration with language presets and cancellation/resource code; OCR runtime/model availability unverified. |
| Book import | Present | `/api/extract/book` and parser modules for PDF/EPUB/DOCX/TXT; corrupt/large inputs unverified. |
| Translation | Present | `/api/translate`, provider/cache logic and online/offline selector in UI; provider availability and quality unverified. |
| Character profiles | Present | Character API, manager and UI controls; persistence and assignment behavior unverified. |
| Voice preview | Present | `/api/preview-voice` and frontend preview action; Edge network and offline engine behavior unverified. |
| Full-project voice | Present | `/api/generate-full-voice`, chunked batching and saved audio metadata; synthesis, concatenation and restart recovery unverified. |
| Video render | Present and tested | `/api/render`, `/api/render-status`, `/api/render-cancel`, FFmpeg renderer; 218-panel full-resolution render validated with ffprobe (h264 1080x1920 + aac 44100Hz stereo, ~6 min, playable). |
| Subtitles and audio/music controls | Present in request/UI surface | Render request includes subtitle, style, silent duration and music options; verify actual FFmpeg result. |
| Manual editing | Present, with scope limits | Source has line editing, voice and character selection, panel mapping, duration/focus controls, line reorder, split/trim, silent-beat removal, undo/redo, save/reopen, and automatic/manual timeline timing. Adding arbitrary new source panels and full independent audio-track editing were not established. |
| Project library and persistence | Present and tested | Project list/load/save/delete routes and JSON project manager; save/reopen/reload verified via `test_project_editor.py` and Phase 1 tests. |
| Export/downloads | Present | Output/workspace serving and project output metadata; path safety, content headers and persistence unverified. |
| Resource monitoring and admission | Present and regression-tested | `backend/resource_manager.py`, status API, RAM/VRAM/disk gates, globally exclusive heavy jobs (render may nest its own TTS preparation), UI polling, and failure release checks. |
| OCR cancellation | Present and regression-tested | `/api/extract/manhwa/cancel` and a UI cancel control stop between panels; the current OCR panel call itself is not interrupted mid-inference. |
| Desktop application | Present and tested | `desktop_app.py`, pywebview and launch batch files; single-instance lock (stale/corrupt lock reclamation fixed), server startup/shutdown smoke test passed, project CRUD verified. Native pywebview window interaction not testable without GUI automation. |
| Test coverage | Present but incomplete | `backend/test_universal_scraper.py`, `test_studio_upgrades.py`, `test_project_editor.py`, `test_emotions.py`, `test_e2e.py`; test execution deferred to relevant phase. |

## Confirmed repository gaps or concerns from inspection

- `frontend/package.json` configures only `dev`, `build`, and `preview`; no frontend lint or test command is declared.
- `backend/requirements.txt` repeats the `playwright` entry and comments out optional local model dependencies, so offline translation/TTS availability is not guaranteed by the default install.
- The frontend is concentrated in `App.jsx`; component-level separation and frontend tests were not found in the tracked file list.
- End-to-end synchronization was exercised on a five-panel fixture with real voices, saved/reopened timeline data, and decoded output; longer chapter timing and GUI playback remain unverified.
- Several important claims in the existing stability notes concern uncommitted files. They are recorded as current worktree state and need runtime verification; no claim is made that they are already reliable.

## Not assessed in Phase 1

No runtime capability for: actual OCR accuracy, provider network access, GUI playback, offline TTS/translation engines, Edge TTS fallback, manual editor GUI interaction, crash recovery, or Windows driver stability was tested in this phase. FFprobe metadata validation and 218-panel render are now complete.
