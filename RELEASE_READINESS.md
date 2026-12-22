# Release Readiness

Audit date: 2026-12-19. Reviewed again 2026-12-19 20:23 Asia/Kolkata. No commit or push was performed.

## Decision

**NOT READY for final local release acceptance.** Automated render validation now passes. Physical offline translation acceptance awaits the user's manual network disconnect; native pywebview GUI acceptance awaits a user-operated desktop session because no Windows GUI automation runtime is callable in this session.

## Feature classification

| Feature/check | Status | Evidence |
|---|---|---|
| FFmpeg/FFprobe installed and versioned | PASS | WinGet Gyan FFmpeg full build at `C:\Users\susib\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin`; both are discoverable on PATH. `ffmpeg` and `ffprobe` report `9.1-full_build-www.gyan.dev`. No binaries downloaded. |
| Phase 5 fresh render, 5 panels | PASS | 1080x1920 H.264 + embedded AAC; MP3 sidecar; duration 4.107s; A/V stream difference 0.023s; full FFmpeg decode passed. |
| Phase 5 fresh render, 15 panels | PASS | 1080x1920 H.264 + embedded AAC; MP3 sidecar; duration 19.773s; A/V stream difference 0.023s; full FFmpeg decode passed. |
| Phase 5 fresh render, 60 panels | PASS | 1080x1920 H.264 + embedded AAC; MP3 sidecar; duration 214.023s; A/V stream difference 0.023s; full FFmpeg decode passed. |
| External media-player playback | NOT TESTED | The videos were fully decoded by FFmpeg, but were not opened in a desktop media player. This is part of pending manual GUI acceptance. |
| Offline model cache files | PASS | Local weights/tokenizer files enumerated; `OFFLINE_NETWORK_TEST.md`. |
| Explicit offline provider selection | PASS | UI selects `opus_mt_dra`; backend uses local-only HF loaders. |
| No online fallback for offline selection | PASS | Public provider API passed while online provider factory was guarded; model-unavailable case errors. |
| 25 English-to-Tamil API translations | PASS (cache-only) | 25 Tamil outputs, 25 unique, no empty output; exact examples in quality report. |
| Physically disconnected host test | BLOCKED | Cache, code guard, project backup and harness checks are ready; awaiting the user's explicit confirmation after manually disconnecting Wi-Fi and Ethernet. |
| Application restart while disconnected | NOT TESTED | New Python process checked the cache; actual desktop restart while disconnected was not performed. |
| Translation quality | PARTIALLY VERIFIED | Sample reveals semantic omission and awkward idioms; human review required. |
| Manual pywebview GUI acceptance | BLOCKED / NOT TESTED | No window interactions performed because no callable Windows GUI automation runtime is available; user-run checklist is in `MANUAL_EDITOR_ACCEPTANCE.md`. |
| Phase 1 desktop regression | PASS | Rerun after correcting stale test assumptions: 6/6. |
| Phase 2 voice synchronization | PASS | Rerun: 5/5. |
| Phase 5 fresh renders | PASS | Current sequential 5/15/60 run passed stream, codec, resolution, duration, A/V sync and full-decode checks. Summary logic now treats any failed check as failure. See `phase5_test_results.json`. |
| Project editor | PASS | Save/reload, auto/manual timing, MP4/MP3/SRT/VTT decode passed. |
| Studio upgrades | PASS | Profile/glossary/render API checks passed. |
| Small E2E | PASS | Real OCR, online translation, voice previews/TTS, render, decode, reopen and fixture hashes passed. |
| Render cancellation | PASS | Active render canceled and state released. |
| Frontend production build | PASS | Vite 6.4.6, 1,577 modules. |
| Python compilation | PASS | `compileall -q backend desktop_app.py` completed in the regression run. |
| Full 218-panel render | NOT RUN | Not repeated; requires separate approval. Historical report exists in `FULL_218_PANEL_VALIDATION.md`. |

## Blocker evidence and remaining work

1. **Offline acceptance:** user must disconnect Wi-Fi/Ethernet and report when the desktop can be restarted offline. No simulated disconnect was performed.
2. **GUI acceptance:** use the prepared five-panel copied fixture and checklist in `MANUAL_EDITOR_ACCEPTANCE.md`; enter actual PASS/FAIL/NOT TESTED results for every interaction.
3. **Media-player playback:** open the final rendered MP4 in a player and confirm picture/audio playback and synchronization; FFmpeg full decode alone is not manual playback evidence.

## Dependencies and resources

See `INSTALLATION_GUIDE.md` for launch commands and model setup. Runtime measured versions: Python 3.13.7, torch 2.14.1+cu126, Transformers 4.57.6, sentencepiece 0.2.3. Offline model cache is ~308 MB for weights plus tokenizer/config. Current fresh-render resource samples are in `phase5_test_results.json`: 68 samples, peak system RAM used 10.79 GiB, minimum available RAM 5.03 GiB, peak GPU memory used 0.77 GiB, peak sampled CPU 91.6%. These are whole-system periodic samples. The full 218-panel render was not run.

Project backup: `.release-backups\release_blocker_20261219_193222` (4,078 files / 1,664,867,668 bytes at initial copy; currently 4,087 files / 1,667,425,918 bytes after adding the GUI/offline fixtures and a pre-edit copy of the acceptance script; `output` including original media copied; `.git`, `backend/.venv`, and `frontend/node_modules` excluded). No user data was intentionally removed. No commit or push was made.
