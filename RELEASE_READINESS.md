# Release readiness

**Status: local release candidate only; public distribution blocked.** The existing PyWebView source launch is the preferred lightweight approach. A setup script may create `backend/.venv`, install reviewed locked dependencies, build `frontend/dist`, and make a shortcut after explicit user action. A portable ZIP is possible only after license review, and should exclude projects, media, model caches, credentials, browser downloads, and unresolved assets. A large bundled executable is deferred.

Application source and venv can live in one folder. Keep user workspaces and generated media in a chosen data folder outside the application folder; keep Hugging Face and EasyOCR caches in user profile locations or explicitly configured persistent paths. Do not delete these during upgrades.

Open gates: [final acceptance](FINAL_ACCEPTANCE_REPORT.md) records physical offline disconnection, native playback and controls, bilingual semantic review, authorized scraping, and FFprobe checks as incomplete. [Third-party notices](THIRD_PARTY_NOTICES.md) records unresolved redistribution rights. Security and dependency version/license review remain required. No installer or portable bundle has been built or verified.

## Task 10B blocker disposition

| Blocker | Status | Actual finding / action |
| --- | --- | --- |
| FFprobe availability | RESOLVED | Existing WinGet `ffmpeg-9.1-full_build/bin/ffprobe.exe` found. The workspace sandbox denied directory access; no reinstall was needed. Unsandboxed preflight passed. |
| FFprobe media checks | RESOLVED | Book MP4 H.264 video 15.583333 s, AAC 15.610000 s, container 15.610000 s; MP3 15.610839 s. Panel MP4 H.264 6.291667 s, AAC/container 6.314875 s; MP3 6.216000 s. The 0.098875 s panel MP4/MP3 difference remains a timing review item. |
| Launcher dependencies | RESOLVED for preflight | Existing venv desktop preflight passed outside sandbox; system Python failed with clear missing-dependency messages. Native window operation still requires manual testing. |
| Physical offline | REQUIRES USER ACTION | Disconnect both Wi-Fi and Ethernet and execute `RELEASE_MANUAL_CHECKLIST.md`. |
| Native PyWebView controls/playback | REQUIRES USER ACTION | Perform and record actual window interactions and normal-close cleanup. |
| Bilingual narration quality | REQUIRES USER ACTION | Review all approved lines against originals; OPUS has a confirmed omission in the Task 09 example. |
| Authorized public scraping | REQUIRES USER ACTION | Supply an authorized public chapter URL for guarded live scraping verification. |
| Third-party redistribution | BLOCKED | Project license absent; font and BGM provenance/rights unresolved; exact Python/JS versions, model cards, FFmpeg codec build, and Playwright browser notices require legal/license inventory. Do not bundle these assets yet. |
| Git hygiene | BLOCKED for packaging | 86 tracked release-backup files and one tracked `.pyc` remain in history/index. Current ignore rules prevent new copies; existing data was preserved. A clean proposed package list is in `RELEASE_CANDIDATE_FILES.md`. No credential-pattern match was found in the routine working-tree scan outside backups; backups require separate review before any inclusion. |

The previous paragraph's FFprobe gate is superseded by the measured results above. Public distribution remains blocked.

## Task 11A source synchronization

**Source-code synchronization: ready for review, not yet approved or committed.** The index contains 91 deletions only (86 historical backup files, one `.pyc`, and four unresolved assets). All remain on disk. `PROPOSED_COMMIT_FILES.md` lists those exact deletions plus 57 proposed source/documentation paths; the latter are not staged. Ignore checks passed, and a candidate-file scan found no private-key, API-key, credential-assignment, model-cache, or generated-media paths. This pattern scan is not a full secret audit; historical commits are unchanged.

FFprobe shows the panel MP3 is 6.216000 s, while three separately encoded cached MP4 segments have video durations 2.333333, 2.000000, and 1.958333 s. Their frame-rounded total is 6.291666 s; final MP4 AAC/container duration is 6.314875 s, one additional 44.1 kHz AAC frame (about 23.22 ms). This explains the 98.875 ms MP4/MP3 difference as segment frame rounding and AAC packet duration. No confirmed renderer defect was changed. Visible playback alignment remains a manual gate.

**Public application release: blocked.** Font and BGM rights remain unresolved, and excluding them can affect Tamil rendering or optional music on a clean machine. Physical offline, native desktop, bilingual quality, authorized scraping, and third-party license review remain open.
