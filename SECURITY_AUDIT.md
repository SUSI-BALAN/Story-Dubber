# Story-Dubber security and release-readiness audit

Date: 2026-12-23. Scope: current local repository and its existing working tree. This was a defensive code review with small synthetic tests; no external systems, large models, or full renders were used.

## Findings

| Severity | Finding and root cause | Affected files | Status |
| --- | --- | --- | --- |
| Critical | No confirmed critical issue in the inspected local-only configuration. | — | None confirmed |
| High | Uploaded files were read wholly into RAM; ZIP entries were also read wholly and had no expanded-size or entry-count bound. Repeated names could overwrite user files. | `backend/main.py` | Fixed with streamed 100 MiB uploads, 25 MiB image entries, 256 MiB expanded ZIP limit, 300-image limit, exclusive unique names, and cleanup on rejection. |
| High | Chapter URLs, image URLs, and redirects could target loopback or private services. Browser navigation and browser-context panel requests had separate paths. | `backend/extractors/manhwa_scraper.py` | Public-address checks added to static requests, redirects, browser routes and browser-context panel fetches; service workers blocked so routes can inspect requests. DNS rebinding remains a risk; see below. |
| High | The direct `main.py` entry point bound all interfaces, and CORS admitted arbitrary web origins with credentials. | `backend/main.py` | Direct run now binds `127.0.0.1`; all HTTP requests require a loopback client; CORS web origins are limited to loopback. Local API has no session authentication, and `file://`/`null` origins remain for desktop compatibility. Do not expose this API to a LAN or the internet. |
| Medium | Lexical workspace checks could accept symlinks that lead outside a registered workspace. Project IDs silently normalized path components, and a symlinked project directory could escape the project root. | `backend/main.py`, `backend/project_manager.py` | Real-path containment and strict project ID validation added. Legacy IDs with interior dots remain supported. |
| Medium | A failed full-voice concat could replace a previous successful track; repeat exports used the same MP4/MP3 name. | `backend/main.py`, `backend/video_maker.py` | Full-voice concat now stages and replaces only on success. Repeat video exports use an available suffix. Existing successful files remain available after failed/cancelled work. |
| Medium | Project manifest writes and the TTS journal used atomic replace but did not flush file data before reporting success. | `backend/project_manager.py`, `backend/tts_engine.py` | Unique manifest temp files and `fsync` before replace; journal append and compaction are flushed and synced. Recovery still depends on filesystem guarantees and valid media files. |
| Low | A Python bytecode file and a full `.release-backups` snapshot are tracked. `playwright` appears twice in `backend/requirements.txt`. A project `LICENSE` and explicit third-party asset/model license inventory are absent. | Repository, `backend/requirements.txt`, `README.md` | Documented only. No user files or Git history were deleted or rewritten. Review before packaging a release. |

## What was already protected

- `video_maker.py` builds FFmpeg commands as argument lists, polls the child for cancellation, kills a stuck child, and cleans temporary segments. Resource admission remains in `resource_manager.py` and the API; no limits were weakened.
- Translation and TTS caches use locks for in-process writers. The TTS journal replays complete entries and ignores a torn final entry. Approved narration and saved project normalization have existing regressions.
- Ollama is restricted to literal loopback, uses bounded timeouts and rejects redirects; offline translation avoids external providers. This audit did not make a live provider request.
- Existing PDF parsing and image decoding reject many malformed inputs, but file-type validation is performed after the upload is stored. The new upload bound limits exposure before parsing.

## Regression evidence

- `backend\.venv\Scripts\python.exe -B -m unittest test_security_audit test_story_memory test_page_script test_resource_manager test_api_resource_rejection test_ocr_pipeline test_task06_cache_and_low_memory test_task06_voice_jobs test_acceptance_story_memory test_universal_scraper -q`: 60 tests ran, OK, 1 skipped (Windows symlink creation unavailable). The focused security tests covered upload/ZIP bounds, duplicate names, private URLs and redirects, CORS, project IDs, symlink checks where supported, existing export retention, and failed full-voice concat.
- `backend\.venv\Scripts\python.exe -B test_project_editor.py`: passed, including small MP4/MP3/SRT/VTT fixtures.
- `backend\.venv\Scripts\python.exe -B test_studio_upgrades.py`: passed, including small render fixtures.
- Python compilation: 37 backend Python files compiled in memory. `npm.cmd run build`: passed. Final `git diff --check` result is recorded below.

## Remaining risks and manual verification

1. **Local API authorization and browser-origin attacks:** Loopback-only access and CORS restrictions reduce exposure, but CORS does not stop every cross-site form request from a browser on the same machine. `file://` and `null` are permitted for existing desktop flows. Add an authenticated local session or request token and verify pywebview/ordinary browser compatibility before a networked release. Never launch Uvicorn with a public bind address.
2. **DNS rebinding:** public DNS answers are checked before requests, but HTTP clients and Chromium may resolve again when connecting. A hostile hostname could change answers between checks. Network-level egress restrictions or connection-time IP pinning are required for a hardened arbitrary-URL scraper.
3. **Output and cache concurrency:** render resource admission serializes normal jobs, but multiple independent backend processes can still race over cache files, segment paths, and export names. Cross-process locking and crash-injection tests remain to be done.
4. **Durability:** directory metadata is not synced on every platform; abrupt power loss can still affect the latest manifest or cache entry. Validate restart recovery on the target Windows filesystem with disposable projects.
5. **Packaging hygiene:** review tracked `.release-backups`, the tracked `.pyc`, duplicate dependency entry, package versions, and third-party font/BGM/model redistribution rights. No dependency vulnerability scan or license compliance determination was made without a controlled dependency database and release inventory.
6. **Manual desktop acceptance:** verify real browser/pywebview imports, URL scraping on a trusted public chapter, live TTS, cancellation, offline isolation with Wi-Fi and Ethernet physically disconnected, and output recovery after an interrupted render. These were not run in this audit.

## Release recommendation

**Not ready for a network-exposed or distributed release.** The local-only build is suitable for continued controlled testing after the final checks below. Prioritize authenticated local API requests and connection-time SSRF protection, then perform the manual desktop and licensing gates.

## Final checks

The final unit suite (60 run, 1 skipped), Python compilation (37 files), and frontend build passed. `test_project_editor.py` and `test_studio_upgrades.py` passed after the final code changes. `git diff --check` passed; both new untracked files also passed a trailing-whitespace check.

## Task 08B hardening update

The Task 08 findings and evidence above describe the earlier audit. This update records the subsequent changes without deleting that history.

### Resolved findings

- **Local browser session (High):** `backend/local_session.py` creates independent unpredictable session and request tokens per server process. The session cookie is HttpOnly and SameSite Strict; unsafe API requests need the in-memory request token and same-origin validation. `backend/main.py` rejects non-loopback clients, unrecognized Host headers, missing/invalid sessions, and unauthorized API or output-file access. CORS grants were removed because both the built UI and Vite development proxy now use the API's own origin. `frontend/src/main.jsx`, `frontend/src/App.jsx`, `frontend/vite.config.js`, and `desktop_app.py` complete the same-origin bootstrap path. Sessions expire when the server restarts. Existing script-style integration clients were updated to perform the handshake.
- **Remote chapter destinations (High):** `backend/extractors/safe_proxy.py` resolves each destination, rejects every connection if any address is non-public, and connects to a checked numeric IP. Requests and Playwright chapter paths use that loopback proxy. Redirects are validated again; browser service workers remain blocked. Local Ollama does not use this proxy and keeps its existing separate loopback restriction. Unsupported browser request methods fail closed.
- **Cross-process writers (Medium):** `backend/file_lock.py` provides Windows `msvcrt` and Unix `flock` advisory locks. Project save/delete transactions, translation-cache merge/prune, TTS journal append/compaction, full-voice concatenation, and video exports use cross-process locks. Existing atomic replacements and fsyncs remain. Repeat exports choose distinct names while holding the export lock.

### Added regression coverage and actual results

- `backend/test_security_hardening.py`: missing/invalid credentials, origin and Host rejection, public-IP pinning, mixed DNS answers, loopback CONNECT rejection, browser scraper fail-closed behavior, independent project/cache writers, interrupted manifest replacement, and concurrent export naming. The first run found a Windows lock-file read conflict; the next broad run found an overly short test-process deadline. Both were corrected, and the focused export test passed.
- `backend/test_security_browser.py`: **passed** against a live local Uvicorn process and headless Microsoft Edge. The built React page bootstrapped the session, read projects, saved a synthetic project through its authenticated fetch path, and received an HttpOnly SameSite Strict cookie. This was a local browser integration test, not live OCR, translation, or TTS.
- `backend/test_desktop_lifecycle.py`: the fixture launcher now checks that its local session endpoint is available before the fake PyWebView starts. It does not establish native desktop interaction.
- `backend/test_security_audit.py`: adapted the prior CORS regression to the new no-CORS same-origin policy.
- The final broad unit-suite result, script-style integration results, build, compilation, and whitespace check appear below once the final rerun completes.

### Remaining risks and release recommendation

- A different program already running under the same local user can call the unauthenticated bootstrap endpoint and obtain its own session. This design protects against browser cross-origin attacks and remote clients, not malware running as the same user. A stronger OS-bound capability channel would require a different desktop architecture.
- Arbitrary public pages can still have complex active content. The guarded proxy was tested with synthetic DNS and loopback fixtures; a live public Manhwa source and its browser redirects have not been exercised in this task. HTTP methods outside GET, HEAD and CONNECT are blocked, so some dynamic readers may fail closed.
- File locks are advisory and coordinate cooperating Story-Dubber processes. External tools that ignore them can still edit workspaces. Power-loss durability and native desktop recovery need manual Windows checks.
- Vite's same-origin proxy and built React page passed build checks; the browser test exercised the built page, not a live Vite development server. The previous `VITE_API_URL` cross-origin override is intentionally inactive; use the same-origin proxy.
- **Distributed-release readiness is not claimed.** Complete live trusted-source scraping, physical offline isolation, native PyWebView and media/player acceptance, licensing review, and a controlled dependency vulnerability assessment before release.

### Task 08B final verification

- `backend\.venv\Scripts\python.exe -B -m unittest test_security_hardening test_security_audit test_desktop_lifecycle test_story_memory test_page_script test_resource_manager test_api_resource_rejection test_ocr_pipeline test_task06_cache_and_low_memory test_task06_voice_jobs test_acceptance_story_memory test_universal_scraper -q`: **75 tests ran, OK, 1 skipped** (Windows symlink creation unavailable), including the interrupted-cache regression. That regression also passed in an earlier isolated run.
- `backend\.venv\Scripts\python.exe -B -m unittest test_security_browser -v`: **1 passed**, using a live local backend and headless Edge.
- `backend\.venv\Scripts\python.exe -B test_project_editor.py`: **passed** with small project and media fixtures.
- `backend\.venv\Scripts\python.exe -B test_studio_upgrades.py`: **passed** with small studio and render fixtures after its test client performed the new session handshake.
- Python in-memory compilation: **43 files passed**, including `desktop_app.py`. `npm.cmd run build`: **passed**. `git diff --check`: **passed** for tracked changes; new files were checked separately for trailing whitespace.

Task 08B modified `backend/main.py`, `backend/local_session.py`, `backend/extractors/manhwa_scraper.py`, `backend/extractors/safe_proxy.py`, `backend/file_lock.py`, `backend/project_manager.py`, `backend/translator.py`, `backend/tts_engine.py`, `backend/video_maker.py`, `desktop_app.py`, `frontend/src/main.jsx`, `frontend/src/App.jsx`, `frontend/vite.config.js`, `backend/test_studio_upgrades.py`, `backend/test_desktop_lifecycle.py`, `backend/test_security_audit.py`, and added `backend/test_security_hardening.py` and `backend/test_security_browser.py`. No existing user files were removed.
