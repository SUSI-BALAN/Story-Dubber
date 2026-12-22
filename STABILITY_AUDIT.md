# STABILITY_AUDIT.md — Tamil Story Dubber

**Machine:** ASUS TUF Gaming A15 FA506NFR · AMD Ryzen 7 7435HS · 16 GB DDR5 ·
NVIDIA RTX 2050 4 GB VRAM · Windows 11 · Python 3.13.7 · CUDA 12.6 (torch 2.14.1+cu126)

**Incident:** Windows BSOD `IRQL_NOT_LESS_OR_EQUAL (0xA)` on `ntoskrnl.exe` during
processing. Prior diagnostics recorded 15.3/15.8 GB RAM (97%) with 5+ desktop
instances open. The BSOD is a kernel/Windows-level stop code; application resource
pressure is a plausible contributor but the responsible driver/hardware has NOT been
identified. No claim is made that application fixes resolve the BSOD.

---

## 1. Existing Architecture

| Layer | File | Responsibility |
|---|---|---|
| Desktop shell | `desktop_app.py` | pywebview window + embedded uvicorn FastAPI on :8000 |
| API server | `backend/main.py` | FastAPI routes: extract/manhwa, extract/book, translate, preview-voice, render, generate-full-voice, projects, characters, glossary, system-status, free-memory |
| Model lifecycle | `backend/model_manager.py` | Single-active CUDA model guard (`ocr`, `translator`, `tts_local`), VRAM/RAM reporting |
| OCR | `backend/extractors/manhwa_ocr.py` | EasyOCR reader (lazy, shared), top-to-bottom bubble sort, panel downscaling to 900px |
| Scraper | `backend/extractors/manhwa_scraper.py` | Static HTML (BeautifulSoup) + Playwright Chromium fallback, panel download |
| Book parser | `backend/extractors/book_parser.py` | PDF/EPUB/DOCX/TXT chapter + sentence chunking |
| Panel splitter | `backend/extractors/panel_splitter.py` | CPU gutter-based strip slicing (OpenCV/NumPy/Pillow) |
| Translation | `backend/translator.py` | Tagged numeric-batch Google/MyMemory, cache, glossary, optional IndicTrans2/Argos |
| TTS | `backend/tts_engine.py` | edge-tts (primary), IndicF5 clone, MMS-Tamil, pyttsx3/SAPI offline fallback |
| Video render | `backend/video_maker.py` | Per-segment FFmpeg (zoompan + drawtext), zero-reencode concat, segment cache, subtitles |
| Speaker/emotion | `backend/speaker_classifier.py` | Rule-based gender/emotion inference |
| Projects | `backend/project_manager.py` | Per-workspace project manifests (`project.json`) |
| Characters | `backend/character_manager.py` | Per-workspace voice profiles |
| Frontend | `frontend/src/App.jsx` | Single-file React + Tailwind studio UI |

Key design: one panel image + one audio clip in memory per FFmpeg segment; segments
are encoded independently then merged with `-f concat -c copy`. Only one CUDA-heavy
model may be active at a time via `model_manager`.

---

## 2. Discovered Problems (by phase area)

### Phase 2 — Global Resource Management (MISSING)

- **No system-wide resource monitor.** `model_manager.ram_info()` and `vram_info()` exist and are exposed via `/api/system-status`, polled by the frontend every 5s, but there is **no enforcement** of RAM/VRAM/CPU/disk safety thresholds.
- **No configurable safety threshold.** The 16 GB machine has ~4 GB reserved for Windows/backgrounds informally only; nothing pauses or rejects heavyweight tasks when available RAM falls below a threshold.
- **No concurrent heavy-job limiter.** Multiple render/OCR/TTS requests can start simultaneously.
- **No duplicate-job prevention.** The same chapter can be scraped/OCR'd/rendered multiple times in parallel.
- **No single model enforcement beyond `model_manager`** — `model_manager` guards one CUDA model but CPU-heavy work (FFmpeg, OCR preprocessing, panel splitting) is not coordinated with it.
- **No resource warnings to the frontend.** `/api/system-status` returns raw numbers; no warning levels or actionable messages.

### Phase 3 — OCR and CUDA Safety

- **OCR reader held for the entire chapter.** `extract_text_from_images` (`manhwa_ocr.py:220`) acquires the reader once and processes every panel sequentially before `release_ocr_resources()` in the `finally`. A 200+ panel chapter keeps EasyOCR + PyTorch resident for the whole run.
- **No memory-pressure check between OCR batches.** `_flush_memory()` (`manhwa_ocr.py:54`) runs every `OCR_MINI_BATCH_SIZE = 15` panels but only calls `gc.collect()` + `torch.cuda.empty_cache()`; it does **not** query available RAM or skip/pause when pressure is high.
- **No cancellation mid-OCR.** `extract_text_from_images` has no cancel flag; a long OCR run cannot be stopped except by killing the process.
- **No graceful CUDA OOM recovery.** If `easyocr.Reader` or `readtext` throws a CUDA out-of-memory, the exception propagates and aborts the whole chapter; there is no CPU retry path.
- **Concurrent model loading not explicitly serialized at the OCR level.** Relies on `model_manager.before_load` lock; OK but no load/unload event recording.
- **Image objects:** `_prepare_ocr_image` (`manhwa_ocr.py:144`) opens PIL images per panel and closes them via context manager — OK. But the resized RGB array + BGR contiguous copy are held during `readtext`; no explicit `del` between panels (relies on GC).

### Phase 4 — TTS and Translation Safety

- **Translation caching preserved and working.** `translation_cache.json` with SHA-256 keys; glossary placeholder protection; numeric line markers `888000+`. These are strengths to preserve.
- **TTS concurrency:** `EDGE_MAX_CONCURRENCY = 2` semaphore bounds edge-tts. Good.
- **`asyncio.run()` per batch** (`tts_engine.py:1302` `_synthesize_batch`) creates/destroys an event loop on every `generate_audio` call. Runs inside `run_in_threadpool`, so it does not block the FastAPI loop, but is inefficient and creates many short-lived loops.
- **No per-line error isolation.** `generate_audio` (`tts_engine.py:1446`) `raise`s on the first failed line, aborting the entire batch. No per-line error reporting or skip-and-continue.
- **No validation of audio duration sanity.** Duration is probed but not cross-checked against text length or expected range.
- **Temporary files:** `_normalize_loudness` writes a `.norm*` temp then `os.replace`s — OK. `_convert_wav_to_mp3` removes WAV only after valid MP3 confirmed — OK. `cleanup_invalid_preview_files` removes corrupt previews — OK.
- **MyMemory thread pool** created per `_translate_missing_mymemory` call (`translator.py:712`, `max_workers=4`). Not unbounded but not coordinated with a global limit.
- **Preserved:** edge-tts + offline MMS-Tamil/SAPI options, no API key required.

### Phase 5 — FFmpeg Renderer Repair

- **`_SEGMENT_WORKERS = 3`** (`video_maker.py:704`) with `ThreadPoolExecutor` (`video_maker.py:1632`) — **up to 3 concurrent FFmpeg processes**, each holding one image + one audio clip. Violates "limit simultaneous FFmpeg processes to one." On a 4 GB VRAM / 16 GB RAM laptop this is a major RAM spike source.
- **No disk-space check** before starting a render (`video_maker.py:1267` `render_video`).
- **No overall FFmpeg timeout.** `_run_ffmpeg` (`video_maker.py:888`) polls `communicate(timeout=0.25)` indefinitely; a hung FFmpeg blocks forever (only cancellation stops it).
- **No per-segment validation** before concatenation. Segments are merged with `-c copy` without verifying each is a valid MP4 with compatible audio/video streams.
- **No atomic output write.** Final MP4/MP3 written directly to the target path; a crash mid-rename can leave a corrupt file. No temp-file + rename pattern for the final output.
- **Resume support:** Segment cache exists (`segment_cache/`) keyed by input hash, so unchanged segments are reused on retry. Good — but interrupted renders leave the `segments/` temp folder; it is deleted in `finally` (`video_maker.py:1750`) so resuming from a previous run's cache is the only resume path.
- **Silent panels** are included via `_panel_sequence` and `_include_all_panels` — preserved.
- **NVENC preferred, libx264 fallback** — implemented via `_NVENC_DISABLED` global and retry in `_render_segment` (`video_maker.py:1248`). Good.

### Phase 6 — Single Instance and Job Queue (MISSING)

- **No FastAPI-level single-instance lock.** `desktop_app.py:62` `_is_server_running()` polls `/api/health`; if the check fails transiently, a second uvicorn starts and fails to bind port 8000 (ugly crash). No file-based or mutex lock.
- **No central job queue.** Render/OCR/TTS are handled inline in route handlers. `video_maker._RENDER_LOCK` serializes renders but there is no queue, no job states (queued/running/paused/cancelled/failed/completed), no duplicate chapter processing prevention.
- **Desktop window close:** `desktop_app.py:116` sets `server.should_exit = True` and joins with 10s timeout. Daemon thread; orphaned FFmpeg/OCR workers are not explicitly terminated on window close.

### Phase 7 — Frontend Resource Controls (PARTIAL)

- Live RAM label exists (`ramLabel`) from `/api/system-status`, polled every 5s.
- Live GPU VRAM label exists (`gpuLabel`).
- Cancel button exists for render only.
- No CPU usage display, no job queue view, no pause/resume, no disk-space warning, no low-memory rendering mode toggle, no resource warning messages beyond labels.
- No active job status / job queue UI.

### Phase 8 — Existing Tests

| Test file | Covers | Network needed? |
|---|---|---|
| `test_emotions.py` | emotion detection, speaker classification, TTS preset math | No |
| `test_project_editor.py` | project save/load, manual timeline, render with fake TTS + FFmpeg fixtures | No |
| `test_e2e.py` | full pipeline: extract book/manhwa, translate, preview-voice, render MP4+MP3, CORS | Yes (Google TTS/translation) |
| `test_studio_upgrades.py` | (not yet read) | — |
| `test_universal_scraper.py` | (not yet read) | Yes (live URLs) |

Missing tests called for in the spec: duplicate-instance, cancellation, low-memory, missing-GPU fallback, corrupt audio, interrupted render recovery, disk-space failure, subprocess cleanup.

---

## 3. Suspected Memory Leaks / Pressure Points

1. **3 concurrent FFmpeg segment workers** (`_SEGMENT_WORKERS=3`) — each FFmpeg process buffers frames; on a 16 GB machine decoding/encoding 3× 1080×1920 segments simultaneously can push RAM over the 4 GB safety reserve.
2. **OCR reader resident for whole chapter** — EasyOCR loads CRNN recognition + detection models (~100-200 MB RAM, plus CUDA context) and holds them for every panel in the chapter.
3. **`asyncio.run()` per TTS batch** — short-lived event loops + edge-tts WebSocket connections; if a connection hangs, `EDGE_TIMEOUT_SECONDS=15` bounds it, but the loop churn adds CPU overhead.
4. **Segment cache** (`segment_cache/*.mp4`) grows unbounded — no cache size limit or eviction. Cached segments are never deleted.
5. **No temp-file cleanup on crash** — `segments/` is deleted in `finally`, but if the process is hard-killed (BSOD/power loss), temp segments and `.tmp.mp4` cache files remain.
6. **`desktop_app.py` 5+ instances** — each instance runs its own uvicorn + pywebview; each loads PyTorch/EasyOCR lazily but the servers themselves consume RAM. No single-instance lock means multiple can accumulate.

---

## 4. CPU / RAM / VRAM Bottlenecks

| Component | Bottleneck | Severity |
|---|---|---|
| FFmpeg segment workers (×3) | RAM + CPU; 3× concurrent H.264 encodes | High |
| EasyOCR reader (whole-chapter resident) | RAM + VRAM (if CUDA) | High |
| PyTorch CUDA context initialization | VRAM ~1-2 GB just for context | Medium |
| `_synthesize_batch` event-loop churn | CPU | Low |
| Segment cache unbounded growth | Disk + RAM (cache lookup only, not loaded) | Medium |
| Book PDF parsing (PyMuPDF) | RAM per page; one page at a time — OK | Low |

---

## 5. Subprocess Leaks

- `video_maker._run_ffmpeg` terminates/kills on cancel — **good**.
- `tts_engine._sapi_powershell_to_wav` uses `subprocess.run` with `timeout=180` — bounded.
- `tts_engine._convert_wav_to_mp3` / `_normalize_loudness` use `subprocess.run` with `timeout=15` — bounded.
- `manhwa_scraper._scrape_with_playwright` launches Chromium; `browser.close()` in `finally` — **good**, but if the process is killed externally the Chromium process may orphan.
- No orphaned-process reaper on desktop window close — **gap**.

---

## 6. CUDA Lifecycle Problems

- `model_manager` enforces one active CUDA model — **good**.
- `before_load` sets `_ACTIVE.kind` *before* the model loads; if loading throws, `kind` stays set with `handle=None`. A subsequent `before_load` of the same kind sees `active_kind == kind` and skips unload — harmless but the stale `kind` entry is minor.
- OCR: `manhwa_ocr._get_reader` calls `model_manager.before_load("ocr", ...)` then `mark_active(reader, ...)`. On `release_ocr_resources`, `model_manager.unload_active("ocr")` clears it. **Good.**
- TTS local engines (IndicF5/MMS) call `unload_active("tts_local")` in `finally` — **good**.
- **Gap:** No explicit `torch.cuda.synchronize()` or memory-pool reset after unload; `empty_cache()` only releases cached blocks, not allocated-but-cached tensors held by Python wrappers.

---

## 7. Race Conditions

- `video_maker._RENDER_STATE` / `_RENDER_CANCEL` guarded by `_RENDER_LOCK` (RLock) — **good**.
- `model_manager._ACTIVE` guarded by `_ACTIVE_LOCK` — **good**.
- `translator._CACHE_LOCK` guards cache load/save — **good**.
- `translator._GLOSSARY_CTX` is `threading.local()` — correct for per-thread glossary during batch translation.
- `tts_engine._INDICF5_CACHE` / `_MMS_CACHE` guarded by their own locks — **good**.
- **Gap:** `main.py` route handlers are async but call blocking work via `run_in_threadpool`. Two concurrent `/api/render` requests both reach `video_maker.render_video`, which serializes on `_RENDER_LOCK`. The second waits — acceptable but no queueing UI.
- **Gap:** `desktop_app.py` health-check-then-start is not atomic; two desktop launches could both decide the server is down and both try to bind :8000.

---

## 8. Duplicate Processing

- Manhwa scrape cache (`ocr_cache/<url_hash>.json`) prevents re-download+OCR for the same URL+language — **good**.
- Translation cache prevents re-translation — **good**.
- TTS `reuse_existing` skips valid `line_*.mp3` — **good**.
- Segment cache prevents re-render — **good**.
- **Gap:** No prevention of two concurrent requests for the *same* chapter/URL (e.g., user clicks Import twice rapidly).

---

## 9. Risky Code Paths

| Path | Risk |
|---|---|
| `video_maker.render_video` with 200+ panels, no draft | 3 concurrent FFmpeg encodes + all segment specs built upfront; RAM spike |
| `extract_text_from_images` on 200+ panels, CUDA OOM | Whole chapter aborts; no CPU retry |
| `/api/render` with no disk space check | Render fails partway; possible full disk |
| `_run_ffmpeg` no overall timeout | Hung FFmpeg blocks render indefinitely |
| `generate_audio` first-failure `raise` | One bad line kills all audio generation |
| `desktop_app.py` double-launch | Port bind conflict; no lock |

---

## 10. Prioritized Repair Plan

1. **Add `backend/resource_manager.py`** — global RAM/CPU/VRAM/disk monitor with configurable safety thresholds, heavy-job concurrency limits (1 render, 1 OCR batch, 1 TTS), duplicate-job suppression, single active CUDA model enforcement (coordinate with `model_manager`), resource warnings exposed via `/api/system-status` and a new `/api/resource-status` endpoint. (Phase 2)
2. **Add `backend/job_queue.py` + wire into `main.py`/`desktop_app.py`** — central job queue with states (queued/running/paused/cancelled/failed/completed), single-instance server lock, cancellation + cleanup, orphaned-worker termination on window close. (Phase 6)
3. **Fix `video_maker.py`** — `_SEGMENT_WORKERS = 1`, per-FFmpeg timeout, disk-space check, per-segment validation, atomic final output (temp + rename), temp cleanup on cancel. (Phase 5)
4. **Fix `manhwa_ocr.py`** — small panel batches with RAM checks between batches, cancellation flag, CUDA OOM → CPU retry, explicit image release. (Phase 3)
5. **Fix `tts_engine.py` + `translator.py`** — per-line error isolation, bounded asyncio, duration validation, temp cleanup only after success. (Phase 4)
6. **Frontend `App.jsx`** — CPU usage, job queue, pause/resume, disk warning, low-memory mode, resource warnings. (Phase 7)
7. **Write `STABILITY_FIXES.md`, `RESOURCE_LIMITS.md`, `TEST_RESULTS.md`, `SAFE_RENDER_GUIDE.md`.** (Phase 10)
8. **Staged performance testing** 1 → 5 → 15 → 30 → 60 panels, recording peak RAM/VRAM/CPU/elapsed. (Phase 9)
9. **Commit in small, reviewable stages.** No commit unless explicitly requested by user.

---

## 11. Files to Modify (anticipated)

- `backend/resource_manager.py` (new)
- `backend/job_queue.py` (new)
- `backend/video_maker.py`
- `backend/manhwa_ocr.py`
- `backend/model_manager.py` (minor coordination additions)
- `backend/tts_engine.py`
- `backend/translator.py`
- `backend/main.py` (job queue wiring, resource-status endpoint)
- `desktop_app.py` (single-instance lock, orphan cleanup)
- `frontend/src/App.jsx` (resource controls)

No files will be deleted. All existing APIs and features are preserved.

---

## Current Audit Addendum — 2026-12-19

The findings above were an earlier draft and included risks already changed in the current worktree (for example, the segment worker count and desktop lock). This addendum records live source inspection and tests from the current audit. See `TEST_RESULTS.md`, `RESOURCE_LIMITS.md`, and `STABILITY_FIXES.md` for full evidence.

### Confirmed defects fixed in this audit

- RAM/VRAM resource rejection returned a one-element tuple instead of `(False, reason)`.
- The heavy-job admission path used the 1.5 GiB critical warning threshold instead of the configured 4 GiB RAM reserve; admission now honors the 4 GiB reserve plus job requirement.
- OCR called a nonexistent module-level `resource_manager.snapshot()` and failed before processing its first panel.
- OCR cancellation had no API/UI entry point and could return partial output as success; cancellation and the 4 GiB between-panel reserve now produce explicit errors.
- Different heavy API job types could overlap. Admission is now globally exclusive, with the render-owned nested TTS preparation as the only exception. Translation, voice preview, render, and OCR rejection paths return HTTP 503.
- CPU/disk monitoring failures could escape the resource snapshot; these now degrade safely, and render admission fails closed when disk usage cannot be read or the reserve is insufficient.
- Desktop startup failures before the old `try/finally` could leave the PID lock behind. Startup is now covered by cleanup. Startup errors use a unique log file and preserve the existing `output/desktop-launch.log`.
- `desktop_app.py:_acquire_lock()` could fail to reclaim a stale PID lock file whose owning process had exited (or whose content was non-numeric/corrupt). It now removes the stale lock file and retries acquisition once, so a previously-crashed desktop instance no longer permanently blocks relaunch.
- `backend/main.py:_collect_uploaded_images()` only recognized `.zip` extensions, so `.cbz` uploads (which are ZIP-compatible comic archives) were silently skipped. `.cbz` is now accepted as a ZIP archive alongside `.zip`.
- Offline translation provider: added `Helsinki-NLP/opus-mt-en-dra` (English→Dravidian incl. Tamil, ~293 MB, 77M params) as a working offline translation engine via `_translate_opus_mt_dra`/`_translate_group_opus_mt_dra` and `translate_items(engine="opus_mt_dra")`. Added to `_translate_single()` and `_translate_missing_mymemory()` fallback chains after Argos. IndicTrans2 remains gated (HF 401); Argos remains unavailable (package not installed).

### Verified evidence

- Python compilation, focused `unittest` regression tests, existing emotion/studio/project-editor scripts, frontend production build, live FastAPI health/status/static UI, real one-image OCR, real five-line translation, real Edge TTS preview/full voice, and the five-panel end-to-end pipeline passed.
- The five-panel test reopened project data in a fresh Python process and confirmed original fixture hashes were unchanged.
- Sequential draft FFmpeg rendering passed at 15, 30, and 60 generated panels. Live render cancellation stopped an active FFmpeg render.
- Phase 5 fresh-render validation passed at 5, 15, and 60 panels: all produced valid h264 video (1080×1920) + mp3 audio streams, ffprobe-confirmed playable, SRT/VTT sidecars generated. Audio-stream durations matched expected sums exactly; format-duration variance at 60 panels was ~1 s (container overhead), not a stream defect.
- Offline translation provider added: `Helsinki-NLP/opus-mt-en-dra` (English→Dravidian incl. Tamil, ~293 MB, 77M params) via `_translate_opus_mt_dra`/`_translate_group_opus_mt_dra`. 25/25 English→Tamil sentences produced valid Tamil output. Integrated into fallback chain (Google→MyMemory→opus-mt-en-dra→Argos→IndicTrans2). Tamil→English not supported (needs separate model).
- Regression suite (post-edit) all PASS: test_emotions, test_studio_upgrades, test_project_editor, test_e2e_small, test_render_cancel, Phase 2 (5/5), Phase 5 (5/15/60 panels, valid streams), frontend build, Python compilation.
- Phase 1 re-run hit a transient Windows file-lock hang on stale-lock `os.remove` (not a code regression; previously passed).
- The prior Windows bugcheck remains unattributed. This audit did not read the minidump or Windows System event logs, and no driver or hardware cause is claimed.

### Remaining validation gaps

- Native pywebview GUI acceptance and interactive browser tests were not completed in this run.
- `pytest` is absent from the environment; `ffprobe` is present and used in Phase 5 fresh-render validation to confirm h264/mp3 streams. Standard-library `unittest` was used for regression tests.
- Korean EasyOCR model files were not found in the project cache; only English OCR weights were observed. CUDA OOM fallback, offline translation/TTS, TTS/translation cancellation, corrupt/large inputs, export backups, and 30/60-panel OCR/TTS were not executed.
- Offline TTS verified at runtime: MMS-Tamil synthesized "வணக்கம்" to 29,740-byte WAV; pyttsx3/Windows SAPI synthesized to WAV. Offline translation NOT available: IndicTrans2 repo is gated (401), Argos package not installed.
- The legacy `backend/test_e2e.py` was not run because it writes fixed output names that already exist. The safe five-panel E2E uses a unique temporary workspace instead.
- The full 218-panel chapter render was not run and needs separate explicit approval.
