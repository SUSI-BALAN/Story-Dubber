# Story-Dubber Task 09 final acceptance report

Date: 2026-12-24. Target: Windows 11, Ryzen 7 7435HS, 16 GB RAM, RTX 2050 4 GB. Decision: **PARTIAL PASS**. The local PDF, OCR, cached offline synthesis, online Edge TTS, small renders, measured merged-audio cues, and real checkpoint recovery ran. Physical offline and native desktop interaction remain open release gates.

## Scope and commands actually run

All commands below ran in the existing repository; backend commands used `backend/.venv/Scripts/python.exe -B`. No dependency or model was installed or downloaded. Existing working-tree changes and prior exports were preserved.

| Command (from `backend/` unless noted) | Outcome |
| --- | --- |
| `python -B task09_live_acceptance.py` | PASS on first full run: original two-page PDF, three original PNG panels, real EasyOCR, cached MMS Tamil, Edge TTS for Female/Male/Female, book MP4/MP3/SRT/VTT, panel MP4/MP3/SRT/VTT. A later concurrent rerun hit the existing 4 GB free-RAM reserve for panel TTS; that refusal is expected resource protection. |
| `python -B task09_offline_probe.py` | PASS: fresh cached OPUS translation and fresh MMS audio with external DNS/socket calls blocked; zero blocked network attempts. |
| `python -B task09_recovery_live.py --cancel` | PASS: actual local Uvicorn and MMS; line 1 checkpoint, pause 200, cancel 200, persisted `cancelled`, server restart, resume 200, completed all three lines. First clip and earlier MP4 SHA-256 hashes unchanged. The separate paused-restart run also reported `interrupted` and resumed to `completed`, but its final print failed due Windows console encoding after the successful HTTP response. |
| `python -B task09_rerender_book.py`, `python -B task09_measure.py` | PASS: corrected book MP4 and MP3 both 15.61 s; full decode exit 0; SRT/VTT cues agree with measured clip offsets. Panel MP4 6.31 s, MP3 6.22 s, full decode exit 0. |
| `python -B -m unittest test_task06_voice_jobs test_security_browser test_security_hardening test_story_memory test_page_script test_ocr_pipeline -q` | PASS: 43 tests in 75.4 s. Includes live built-UI session test in headless Edge, security, and mocked recovery regressions. |
| `python -B -m unittest test_desktop_lifecycle -q` | PASS: 4 launcher lifecycle tests. These use fixtures and do not prove a native window was operated. |
| `python -B test_project_editor.py`, `python -B test_studio_upgrades.py` | PASS: real short media fixture, persisted cues after reopen, manual/automatic timing, render exports, glossary and character API. |
| `npm.cmd run build` (from `frontend/`) | PASS: production Vite build, 1,582 modules. |
| Python in-memory `compile(...)` over backend `.py` excluding `.venv` | PASS: 47 files. |
| `git diff --check` | PASS; Git emitted only existing LF-to-CRLF warnings. |

An early focused run failed four recovery tests because their merge stub returned a path rather than cue records; the compatibility fallback was fixed and the rerun passed. An initial cover render exposed a real timing bug: without FFprobe, it used the sum of speech clips (14.66 s) and lost the 0.95 s page pause. A second render exposed subtitle scaling even when exact cue offsets were supplied. Both were fixed; the final measured result is below.

## Real book workflow

The original fixture is `output/task09_live/original_two_pages.pdf`. Extraction returned two page blocks in order, removed the repeated title and page footer, and placed page 1's ending in page 2's read-only `prev_tail`. The project stored glossary `Nila = நிலா`, the original text, two manually approved Tamil narrations, and audio links. Save, load, and a second load after media generation retained approved narration and measured full-voice cues. This validates persistence through API and disk manifests; a human did not approve the fixture narration in the UI.

The cached OPUS-MT draft for “Nila carried the blue lantern into the library. She found a map on the table.” was `நிலா அவள் மேசையில் ஒரு வரைபடத்தைக் கண்டுபிடித்தாள்.` It dropped the blue lantern and library clause even though the automatic path marked it translated. This is a confirmed semantic failure, so bilingual review is mandatory before approving real stories. A provider-only online Google translation attempt on “The bronze key rests beneath the lamp.” returned `Translation unavailable: no eligible provider produced valid Tamil narration`; online translation is **tested but unavailable** in this run. No optional LLM provider was configured, so those providers are **NOT TESTED**.

## Real manhwa workflow

Three original 900×500 panels were generated locally. EasyOCR returned, in order: `NILA FOUND A MAP`, `THE BRIDGE IS NEAR`, `WE REACHED THE GARDEN`. Female/Male/Female character assignments generated three separate Edge TTS clips of 2.30, 1.94, and 1.97 s and rendered an MP4 with MP3 and Tamil SRT/VTT. Manual approved Tamil captions were used for the render. This demonstrates speaker presets on actual clips; a listener has not judged whether the tones are suitably distinct. A separate live Tanglish translation quality check for these panels was **NOT TESTED**. Public-source scraping was **NOT TESTED** because no authorized public chapter URL was supplied; the existing guarded proxy was preserved.

## Provider availability and offline isolation

| Provider | Task 09 result |
| --- | --- |
| Google online translation | Attempted provider-only; no valid narration returned. FAIL for this environment. |
| Cached OPUS-MT | PASS for loading and output under blocked external DNS/socket access; semantic quality FAIL on the book example above. |
| Edge TTS | PASS: three actual character-specific panel MP3s on the first live run. Requires online connectivity. |
| Cached MMS Tamil | PASS: fresh offline audio, two book pages and the blocked-network probe. |
| Optional configured LLM / IndicTrans2 | NOT TESTED; no configured LLM provider and no cached IndicTrans2 model. |
| FFprobe | NOT TESTED: no executable discoverable on this machine. FFmpeg is available through the existing imageio bundle. Duration checks used the existing MoviePy fallback and FFmpeg container inspection/full decode. |

The offline probe set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`, rejected external socket connections and DNS, and observed zero external attempts. This is process-level isolation, **not physical offline acceptance**. Follow [PHYSICAL_OFFLINE_CHECKLIST.md](PHYSICAL_OFFLINE_CHECKLIST.md) only after both Wi-Fi and Ethernet are disconnected.

## Audio synchronization measurements

The backend now probes every actual generated clip and inserted pause MP3, returns each `start`, `end`, `duration`, and `pause_after`, and persists `full_voice_cues` in the project. The frontend timeline uses these offsets after generation and reopen, shows the pause gap, positions the playhead from media time, and updates the selected clip during active playback. The book cover renderer uses the same offsets for SRT/VTT and no longer scales them to fill a pause. Existing manual duration overrides still control segment render timing; they do not retime already-generated speech.

| Item | Measured result |
| --- | --- |
| Book page 1 clip | 0.000–7.150 s |
| Encoded page pause | 7.150–8.100 s, 0.950 s |
| Book page 2 clip | 8.100–15.610 s |
| Final book MP4 / MP3 | 15.61 / 15.61 s; difference 0.00 s at the probe's 0.01 s resolution |
| Book SRT and VTT | 0.000–7.150 s and 8.100–15.610 s |
| Panel MP4 / MP3 | 6.31 / 6.22 s; video is 0.09 s longer; SRT/VTT end 6.210 s |

The book and panel MP4s decoded both audio and video streams with FFmpeg exit code 0. FFprobe-specific stream measurements were unavailable. Browser playhead seeking and visible clip/page/panel transitions during actual playback were **NOT TESTED** in a native window or interactive browser. The headless Edge test verifies session bootstrap and authenticated save, not media playback.

## Recovery and desktop status

The real Uvicorn/MMS cancellation run proved a persisted first-line checkpoint, pause, cancel, restart, resume/retry, cache reuse by unchanged first-clip hash, and unchanged earlier successful MP4 hash. The existing four voice-job tests also cover pause, cancel, duplicate rejection, interrupted checkpoint, and resume with controlled stubs. Approved narration remained true in the saved book project. The first paused-restart run resumed and its manifest reached `completed` with three IDs; its console output was interrupted by a Windows `cp1252` Unicode print error after the HTTP response, so the separate cancel run provides the complete final assertion.

PyWebView imports successfully and four desktop lifecycle tests passed. Actual native window startup/shutdown, clipboard, folder selection, audio/video playback, project persistence through the native controls, and child-process cleanup after a user close are **NOT TESTED**. The browser session test cannot substitute for these interactions.

## Confirmed fixes and remaining release blockers

1. Fixed the approximate merged-audio timeline by persisting probed clip and pause offsets and using them in the frontend and cover subtitles.
2. Fixed the cover video truncation when FFprobe is absent by using the existing MP3 duration fallback; the earlier render was 14.66 s against 15.61 s of audio. Fixed the follow-up subtitle scaling bug; final cues now leave the measured pause blank.
3. Preserved compatibility with mocked recovery tests, and added a real-media persistence assertion for the measured cues.

Release blockers: human bilingual semantic review of every OPUS/Tanglish draft; authorized public-source scraper check; physical Wi-Fi and Ethernet disconnection test; actual PyWebView interaction and playback; interactive timeline/playhead verification; FFprobe-based stream verification when the executable is available; third-party asset/model licensing and the outstanding security audit risks before distribution. The current result supports controlled local use only and is **PARTIAL PASS** for final acceptance.
