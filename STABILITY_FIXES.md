# Stability Fixes

Repairs made and verified in the current worktree during this audit. Existing user modifications were present at the start and were preserved.

## Fixed

- `backend/resource_manager.py`: corrected malformed RAM/VRAM rejection tuples, enforced the configured 4 GiB RAM reserve, made CPU/disk sensor failures fail soft, added render disk-reserve rejection, made admission atomic, and serialized OCR/translation/TTS/render across job types with a nested render-owned TTS exception.
- `backend/extractors/manhwa_ocr.py`: fixed the resource-manager singleton call that previously raised `AttributeError` on the first panel; stopped resetting a pending cancellation inside the worker; cancellation now raises instead of returning partial blocks; low RAM stops at the 4 GiB reserve instead of silently omitting remaining panels.
- `backend/main.py`: added an OCR cancellation endpoint and UI-accessible API behavior; mapped OCR cancellation to HTTP 409 and resource rejection to HTTP 503; gated translation and voice previews; passed render ownership to nested TTS preparation; maps TTS resource rejection to HTTP 503.
- `frontend/src/App.jsx`: added a Cancel OCR control available during manhwa extraction.
- `desktop_app.py`: moved startup under a `try/finally` so failure during frontend build/import releases the PID lock and shuts down a server started by this process.
- `backend/video_maker.py` already uses one segment worker and bounded FFmpeg subprocess cancellation/timeout paths; this audit verified the 15/30/60 draft render path.

## Regression coverage added

- `backend/test_resource_manager.py`: RAM/VRAM/disk rejection, global exclusivity, nested render/TTS, duplicate admission/release, and sensor failure behavior.
- `backend/test_ocr_pipeline.py`: singleton resource snapshot, reading order, cancellation, and RAM reserve stop.
- `backend/test_api_resource_rejection.py`: conflicting render/translation/preview/full-voice requests return HTTP 503 and release the test job slot.
- `backend/test_desktop_lifecycle.py`: startup failure releases the owned lock and lock release does not remove another PID's lock.
- `backend/test_e2e_small.py`: real five-panel pipeline with disposable media, saved/reopened project, fresh-process manifest reload, hashes, FFmpeg stream decode, and sampled resource peaks.
- `backend/test_render_15panel.py` supports bounded 15/30/60-panel draft scaling.
- `backend/test_render_cancel.py`: requests cancellation through the API while a real FFmpeg render is active.
- `backend/test_project_editor.py`: decodes actual MP4 video/audio streams and MP3 output through bundled FFmpeg.

## Not claimed as fixed

- No application change diagnoses or fixes the prior Windows `IRQL_NOT_LESS_OR_EQUAL (0xA)` incident. The dump and system event logs were not read in this workspace audit; no cause is attributed to Story-Dubber, `ntoskrnl.exe`, Realtek, NVIDIA, or hardware.
- The app does not interrupt a single in-progress EasyOCR inference mid-panel; it cancels at the next panel boundary.
- Translation and TTS cancellation endpoints are not implemented.
- Manual editor controls do not establish arbitrary new panel creation or a full multitrack audio editor.
- Native pywebview GUI acceptance and frontend interaction automation remain pending.
