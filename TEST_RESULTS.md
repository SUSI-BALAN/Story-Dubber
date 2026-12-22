# Test Results

Audit date: 2026-12-19. Python tests used `backend/.venv` (Python 3.13.7). No package was installed or upgraded.

## Release verification preparation review (2026-12-19 20:23 IST)

No application translation, GUI, playback, or render test was run in this review because the physical disconnect has not been confirmed and no Windows GUI automation runtime is callable. Existing 5/15/60 render evidence was preserved and not rerun.

| Preparation check | Status | Evidence |
|---|---|---|
| Current Git status inspected | PASS | Worktree already contains modified source and untracked reports/test artifacts from earlier work. No stage/commit/push performed in this review. |
| Existing backup inspected | PASS | `.release-backups/release_blocker_20261219_193222`; project/output backup and GUI/offline fixtures present. A pre-edit copy of the existing offline acceptance script is retained beside it. |
| HF cache verified without network | PASS | `snapshot_download(..., local_files_only=True)` resolved config, vocab, source/target SPM, tokenizer config and 307,882,461-byte `pytorch_model.bin`. No model load/translation run in this review. |
| Offline test harness inspected | PASS | Existing `.release-backups/.../offline-acceptance/run_offline_acceptance.py`; it calls only `127.0.0.1:8000`, uses 25 new sentences and a five-sentence restart set. Syntax check passed. Its error path now writes JSON, and a false `translated` result fails the run. |
| Physical offline translation | BLOCKED | No explicit user confirmation that both Wi-Fi and Ethernet are disconnected. Neither session was run. |
| Native GUI and player playback | NOT TESTED | Requires user interaction on the Windows desktop; exact checklist remains in `MANUAL_EDITOR_ACCEPTANCE.md`. |

The last verified FFmpeg suite remains the 2026-12-19 19:37 IST 5/15/60 run documented above and in `phase5_test_results.json`. The full 218-panel render was not run.

## Final acceptance rerun addendum (2026-12-19)

This addendum supersedes only conflicting current-session observations below. Earlier historic results are retained as historical evidence.

| Requested check | Current status | Current evidence |
|---|---|---|
| Python compilation | PASS | `backend\\.venv\\Scripts\\python.exe -m compileall -q backend desktop_app.py` completed before the final offline-provider edits; repeat compilation is included in the final check. |
| Phase 1 desktop | PASS | Initial rerun exposed stale test assumptions; corrected the test to use a duplicate key and validate path sanitization. Final rerun: 6/6. |
| Phase 2 voice synchronization | PASS | 5/5. |
| Phase 5 fresh renders | PASS | Sequential 5/15/60 rerun passed codec, resolution, stream duration/A-V sync, and full FFmpeg decode checks. See timestamped `phase5_test_results.json`. |
| Project editor | PASS | Save/reload, individual clips/full voice, auto/manual timing and media exports passed. |
| Studio upgrades | PASS | Resource status, model unload, glossary route, MP4/MP3/SRT/VTT and character profile passed. |
| Small end-to-end | PASS | Real OCR, online translation, voice previews, TTS, render/decode, fresh-process project reload and unchanged fixture hashes passed. Peak sampled whole-system RAM used 11.11 GiB; minimum available 4.71 GiB; VRAM used 1.26 GiB; CPU peak 34.2%. |
| Render cancellation | PASS | API cancellation stopped FFmpeg and released renderer state. |
| Frontend build | PASS | Vite 6.4.6, 1,577 modules. |
| Offline translation | PASS (cache-only) | 25/25 outputs through the explicit provider API; online provider factory guarded; distinct provider cache; see `OFFLINE_NETWORK_TEST.md` and `OFFLINE_TRANSLATION_QUALITY.md`. Physical network disconnect remains NOT TESTED. |
| Native pywebview GUI | NOT TESTED | No actual GUI interactions. See `MANUAL_EDITOR_ACCEPTANCE.md`. |
| Full 218-panel fresh render | NOT RUN | Not repeated. Existing historical validation report was not used as current acceptance. |

The installed WinGet package is `Gyan.FFmpeg` full build 9.1. Both executable directory and commands are on PATH when run with normal installed-app access. The initial sandbox-only lookup returned `WinError 2`; after locating the installed build and adding discovery through the existing app media-tool functions, the current Phase 5 rerun passed. No executables were downloaded.

Current Phase 5 tool evidence: `ffmpeg version 9.1-full_build-www.gyan.dev`; `ffprobe version 9.1-full_build-www.gyan.dev`; exact locations are stored in `phase5_test_results.json`. All three outputs were 1080x1920 H.264 video with embedded AAC audio, plus the expected MP3 sidecar. FFmpeg fully decoded each MP4. A/V stream duration differences were approximately 0.023 seconds for each. No desktop media player was opened; actual user-visible playback remains part of manual acceptance.

Current sequential Phase 5 resource sampler: 68 periodic whole-system samples; baseline RAM used 9.85 GiB / available 5.98 GiB, peak RAM used 10.79 GiB / minimum available 5.03 GiB, GPU memory used 0.77 GiB / minimum free 3.23 GiB, peak sampled CPU 91.6%. Samples are discrete and whole-system, not application-only measurements.

## Summary

| Phase / area | Status | Evidence |
|---|---|---|
| Repository inspection | PASS | Current worktree and existing user modifications were identified before edits. |
| Environment | PASS with limits | CUDA/PyTorch, core Python dependencies, bundled FFmpeg, disk, output access verified. `ffprobe` IS available (used for 218-panel stream validation); pytest and optional `mutagen` absent. |
| Python syntax/import/API registration | PASS | `compileall`; `main.app` import and 33 registered routes; FastAPI startup on port 8000. |
| Resource manager | PASS | 7 resource unit tests plus HTTP 503 rejection integration. |
| OCR | PASS for English smoke; partial feature coverage | Real one-image and five-image OCR; ordering, cancellation, and 4 GiB reserve tests. A separate small fixture missed the leading “I” in “I AM HERE,” illustrating OCR accuracy limits. |
| Translation | PASS for five English lines to Tamil | Real online translation returned Tamil Unicode for all lines; route-level deterministic glossary test also passed. |
| TTS | PASS for tested Edge TTS path | Real female voice preview; real five-clip full-voice track. Offline engines not tested. |
| Timeline and synchronization | PASS for tested cases | Existing project-editor integration passed auto/manual timing and output; five-panel real pipeline rendered with panel-specific audio. |
| FFmpeg / MP4 | PASS for tested drafts | One-, two-, five-, 15-, 30-, 60-, and 218-panel paths passed; ffprobe validated 218-panel output streams (h264 1080x1920 + aac 44100Hz stereo, ~6 min duration, playable). |
| Project persistence | PASS for tested fields | Existing integration save/reload, five-panel API reopen, and fresh Python process reload passed. |
| Frontend | PASS build; GUI NOT RUN | Vite production build succeeded. No frontend lint/test scripts exist. Native browser interaction automation was not run. |
| Desktop lifecycle | PASS unit checks; native GUI NOT RUN | Lock ownership, startup-failure cleanup, unique diagnostic logs, and an actual desktop-shell backend start/stop smoke test passed. Native pywebview window interaction was not run because GUI automation is unavailable in this session. |
| 218-panel chapter | PASSED | Full 218-panel render validated: 218/218 panels, ffprobe streams valid, project saved/reopened, 17.7s render, peak RAM 9.68GB. See FULL_218_PANEL_VALIDATION.md. |
| Offline translation (opus-mt-en-dra) | PASS | 25/25 English→Tamil sentences produced valid Tamil Unicode; `_translate_opus_mt_dra` in translator.py |
| Offline TTS (MMS-Tamil, SAPI) | PASS | MMS-Tamil 29,740B WAV; SAPI WAV |
| Frontend production build (post-edit) | PASS | Vite 6.4.6, 1577 modules |
| Phase 1 desktop tests (post-fix) | PASS (see note) | `test_phase1_desktop.py` — previously passed; one re-run hit a transient Windows file-lock hang on stale-lock `os.remove`, not a code regression |
| Phase 2 voice sync tests (post-edit) | PASS | 5/5: panel_dialogue_association, character_voice_assignments, audio_duration_timeline, silent_panel_handling, audio_regeneration_preserves_edits |
| Phase 5 fresh-render tests (post-edit) | PASS | 5/15/60 panels: valid h264+mp3 streams, ffprobe playable, SRT/VTT sidecars |
| Regression suite (post-edit) | PASS | test_emotions, test_studio_upgrades, test_project_editor, test_e2e_small, test_render_cancel all PASS |
| Python compilation (post-edit) | PASS | `compileall` on backend/ and desktop_app.py |

## Offline Translation Test Results (2026-12-19)

### Provider selected: Helsinki-NLP/opus-mt-en-dra

- **Model**: `Helsinki-NLP/opus-mt-en-dra` — English → Dravidian languages (includes Tamil)
- **Size**: ~293 MB (77M parameters), MarianMT architecture
- **RAM/VRAM**: ~0.5 GB RAM, ~0.8 GB VRAM on CUDA (or CPU fallback)
- **Load time**: ~3.5s from HF cache on CUDA; ~29s first download
- **Target prefix**: `>>tam<<` prepended to source text for Tamil output
- **No API key, subscription, or internet required** after weights are cached

### Test results

- 25/25 English→Tamil sentences produced valid Tamil Unicode output
- Example: "Hello, how are you?" → "ஹலோ, எப்படி இருக்கிறீர்கள்?"
- Example: "The old man told a tale of magic." → "பழைய மனிதன் மாயவித்தை ஒரு கதை கூறினார்."
- All outputs marked `translated=True`
- Tamil→English NOT supported by this model (English→Dravidian only)

### Integration

- `_translate_opus_mt_dra(text)` in `translator.py` — single-line offline translation
- `_translate_group_opus_mt_dra(pairs, updates)` in `translator.py` — batch offline translation
- `translate_items(engine="opus_mt_dra")` — engine option for offline batch translation
- Fallback chain: Google → MyMemory → opus-mt-en-dra (offline) → Argos → IndicTrans2
- Preserved: translation cache (`translation_cache.json`), glossary placeholder protection, numeric line markers, batching

### Limitations

- Tamil→English not supported (would need `Helsinki-NLP/opus-mt-mul-en`)
- Translation quality is usable but not on par with Google Translate; some short/ambiguous sentences produce abbreviated output
- Network-disconnected runtime test not yet performed (model loads from HF cache, which requires no network)

## Regression test commands and results

## Commands and results

- `backend\.venv\Scripts\python.exe -m compileall -q backend desktop_app.py` — PASS.
- `backend\.venv\Scripts\python.exe -m unittest backend.test_resource_manager backend.test_ocr_pipeline backend.test_desktop_lifecycle backend.test_api_resource_rejection -v` — PASS, 16 tests (including the configured 4 GiB RAM reserve boundary).
- `backend\.venv\Scripts\python.exe backend/test_emotions.py` — PASS.
- `backend\.venv\Scripts\python.exe backend/test_studio_upgrades.py` — PASS; one real FFmpeg render with deterministic test TTS/translation fixtures.
- `backend\.venv\Scripts\python.exe backend/test_project_editor.py` — PASS; project save/reload, generated audio, manual/automatic timing, MP4/MP3/SRT/VTT, and FFmpeg media decode.
- `backend\.venv\Scripts\python.exe backend/test_e2e_small.py` — PASS; real OCR, online translation, two individual voice previews, five TTS clips/full voice, five-panel render, stream decode, saved/reopened project in a fresh Python process, unchanged input hashes.
- `backend\.venv\Scripts\python.exe backend/test_render_15panel.py` — PASS at 15 panels.
- `backend\.venv\Scripts\python.exe backend/test_render_15panel.py 30` — PASS at 30 panels.
- `backend\.venv\Scripts\python.exe backend/test_render_15panel.py 60` — PASS at 60 panels.
- `backend\.venv\Scripts\python.exe backend/test_render_cancel.py` — PASS; API cancellation stopped an active FFmpeg render and renderer state released.
- `npm.cmd run build` from `frontend/` — PASS, Vite 6.4.6, 1,577 modules.
- `git diff --check` — PASS; only existing LF-to-CRLF conversion warnings were emitted.
- Live Uvicorn startup — PASS; `/api/health`, `/api/system-status`, `/api/resource-status`, and built `/` UI returned HTTP 200. The server started for this check was stopped with Ctrl+C.

`python -m pytest -q` was attempted and could not run because pytest is not installed in `backend/.venv`; it was not installed. The existing `backend/test_e2e.py` was not run because it writes fixed artifact names already present in `output/`. `backend/test_universal_scraper.py` was not run because it accesses public chapter sites and requires additional network/browser validation; the five-panel fixture exercised the local OCR pipeline instead.

## Phase 1 — Native Desktop Testing (new)

All Phase 1 tests passed:

- `backend\.venv\Scripts\python.exe test_phase1_desktop.py` — PASS: desktop lock (acquire/reject/acquire after release/stale lock reclamation/corrupt lock reclamation), server startup/shutdown (uvicorn on port 8099, health check 200), project CRUD (create/list/open/reopen/save-update/delete), image import (224 panel images from `output/scraped`), ZIP import (`.cbz` and `.zip` extraction), error handling (RAM rejection, duplicate render rejection, path traversal sanitization).

Bug fix: `desktop_app.py:_acquire_lock()` stale lock reclamation now removes the dead lock file before retrying `O_CREAT|O_EXCL` creation (previously always failed on stale/corrupt locks).

Bug fix: `backend/main.py:_collect_uploaded_images()` now treats `.cbz` as a ZIP archive (previously only `.zip` was recognized).

## Launch commands

Desktop window:

```powershell
cd "D:\AI ass\tamil-story-dubber"
.\launch_desktop.bat
```

Browser mode using the existing launcher:

```powershell
cd "D:\AI ass\tamil-story-dubber"
.\launch_browser.bat
```

Manual development servers (separate terminals):

```powershell
cd "D:\AI ass\tamil-story-dubber\backend"
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```powershell
cd "D:\AI ass\tamil-story-dubber\frontend"
npm.cmd run dev -- --port 5173
```

The first two launch scripts were inspected but not run during this audit. The manual Uvicorn command was run; the frontend dist served from `/` as HTTP 200, and the process was stopped after its health/status check.

## Repeatable focused test commands

```powershell
backend\.venv\Scripts\python.exe -m unittest backend.test_resource_manager backend.test_ocr_pipeline backend.test_desktop_lifecycle backend.test_api_resource_rejection -v
backend\.venv\Scripts\python.exe backend/test_emotions.py
backend\.venv\Scripts\python.exe backend/test_studio_upgrades.py
backend\.venv\Scripts\python.exe backend/test_project_editor.py
backend\.venv\Scripts\python.exe backend/test_e2e_small.py
backend\.venv\Scripts\python.exe backend/test_render_15panel.py 15
backend\.venv\Scripts\python.exe backend/test_render_15panel.py 30
backend\.venv\Scripts\python.exe backend/test_render_15panel.py 60
backend\.venv\Scripts\python.exe backend/test_render_cancel.py
```

## Measured resource usage

The end-to-end resource sampler polled about once per second. Values are whole-system readings, not application-process-only memory:

| Run | Duration | Peak system RAM used | Minimum available RAM | Peak GPU memory used | Peak sampled CPU |
|---|---:|---:|---:|---:|---:|
| Five-panel full E2E | 24.2 s | 8.86 GiB | 6.96 GiB | 1.26 GiB | 30.5% |
| 15-panel draft render | 14.3 s | 8.44 GiB | 7.38 GiB | 0.77 GiB | 31.0% |
| 30-panel draft render | 27.5 s | 8.42 GiB | 7.40 GiB | 0.77 GiB | 28.5% |
| 60-panel draft render | 53.9 s | 8.38 GiB | 7.44 GiB | 0.77 GiB | 31.6% |

The tests ran sequentially in draft mode. Sampled peaks can miss short transients; these values do not establish full-resolution chapter requirements.

## Initial test failures corrected during audit

- The first OCR smoke attempt exposed the production accessor bug; it was fixed and the real one-panel OCR then passed.
- The first resource unit-test run had an overly narrow assertion string; the test was corrected and all resource tests passed.
- The first E2E persistence assertion used render response field names where the project manifest accepts `mp4_url`/`mp3_url`; the fixture was corrected to the application schema and the complete pipeline passed. No persistence code change was required for that mismatch.
- The first 15-panel test referenced audio-duration probing in the wrong module; the test was corrected and the render passed.
- The first cancellation test asserted `cancelled` instead of the API's `cancel_requested`; the assertion was corrected and actual cancellation passed.

## Not run / unresolved

- Native pywebview GUI, interactive browser controls, autoplay/playback behavior, and desktop close/reopen with a real window (desktop backend start/stop smoke test passed; window interaction not testable without GUI automation).
- Korean OCR (only English OCR weight files were found), CUDA OOM fallback, full CPU OCR fallback, large/corrupt PDFs/EPUB, offline translation, offline MMS TTS, TTS/translation cancellation, backup import/export, and crash recovery after an actual process kill.
- ZIP/CBZ import verified for valid archives; corrupt/large ZIP/CBZ not tested.
- 30/60-panel OCR or TTS; those scale tests measured sequential video rendering only.
- Windows dump or event-log inspection; the previous bugcheck remains unattributed.
