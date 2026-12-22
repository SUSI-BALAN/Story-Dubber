# Release Readiness

Audit date: 2026-12-19. No commit or push was performed.

## Decision

**NOT READY for final local release acceptance.** The explicit offline provider and cache-only translation path pass in this session, but the required physically disconnected test and native pywebview manual acceptance remain pending. Phase 5 fresh-render verification could not complete its current `ffprobe` validation because standalone `ffprobe` was not available on PATH. Do not claim these gates passed.

## Feature classification

| Feature/check | Status | Evidence |
|---|---|---|
| Offline model cache files | PASS | Local weights/tokenizer files enumerated; `OFFLINE_NETWORK_TEST.md`. |
| Explicit offline provider selection | PASS | UI selects `opus_mt_dra`; backend uses local-only HF loaders. |
| No online fallback for offline selection | PASS | Public provider API passed while online provider factory was guarded; model-unavailable case errors. |
| 25 English-to-Tamil API translations | PASS (cache-only) | 25 Tamil outputs, 25 unique, no empty output; exact examples in quality report. |
| Physically disconnected host test | NOT TESTED | Adapter was not disconnected. Required before offline release claim. |
| Application restart while disconnected | NOT TESTED | New Python process checked the cache; actual desktop restart while disconnected was not performed. |
| Translation quality | PARTIALLY VERIFIED | Sample reveals semantic omission and awkward idioms; human review required. |
| Manual pywebview GUI acceptance | NOT TESTED | No window interactions performed; detailed table in `MANUAL_EDITOR_ACCEPTANCE.md`. |
| Phase 1 desktop regression | PASS | Rerun after correcting stale test assumptions: 6/6. |
| Phase 2 voice synchronization | PASS | Rerun: 5/5. |
| Phase 5 fresh renders | PARTIALLY VERIFIED | Script attempted 5/15/60; ffprobe invocation failed with WinError 2. Report's `all_passed: true` is inconsistent with all three `render_ok:false` results. Prior 2026-12-19 report had successful renders, but this acceptance rerun is not a pass. |
| Project editor | PASS | Save/reload, auto/manual timing, MP4/MP3/SRT/VTT decode passed. |
| Studio upgrades | PASS | Profile/glossary/render API checks passed. |
| Small E2E | PASS | Real OCR, online translation, voice previews/TTS, render, decode, reopen and fixture hashes passed. |
| Render cancellation | PASS | Active render canceled and state released. |
| Frontend production build | PASS | Vite 6.4.6, 1,577 modules. |
| Python compilation | PASS | `compileall -q backend desktop_app.py` completed in the regression run. |
| Full 218-panel render | NOT RUN | Not repeated; requires separate approval. Historical report exists in `FULL_218_PANEL_VALIDATION.md`. |

## Remaining release blockers

1. Run the offline translation and application restart with the host physically disconnected; log evidence in `OFFLINE_NETWORK_TEST.md`.
2. Complete the pywebview interactions in `MANUAL_EDITOR_ACCEPTANCE.md`.
3. Re-run Phase 5 render validation with a usable `ffprobe` (or a test validator that uses the bundled FFmpeg) and fix its false `all_passed` summary before relying on it.
4. Reconcile fresh-render measurements with the current run: five-panel E2E peaked at 11.11 GiB system RAM used and 1.26 GiB GPU memory used in sampled whole-system readings.

## Dependencies and resources

See `INSTALLATION_GUIDE.md` for full app launch commands and model setup. Runtime measured versions: Python 3.13.7, torch 2.14.1+cu126, Transformers 4.57.6, sentencepiece 0.2.3. Offline model cache is ~308 MB for weights plus tokenizer/config. Existing 15/30/60 draft measurements and historical 218-panel measurements are in `RESOURCE_LIMITS.md` and `FULL_218_PANEL_VALIDATION.md`; the latter is historical and was not repeated.

No user data was intentionally removed. Regression scripts wrote their normal test reports/artifacts under the workspace output; review `git status` before any later staging. No commit or push was made.
