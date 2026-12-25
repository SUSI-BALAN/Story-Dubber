# Story-Dubber

**Release status:** controlled local release candidate, not ready for public distribution. See [installation](INSTALLATION_GUIDE.md), [release gates](RELEASE_READINESS.md), and [third-party inventory](THIRD_PARTY_NOTICES.md). Launchers do not download dependencies or models. Translation drafts require bilingual review.

**Turn Manhwa chapters and books into Tamil-dubbed videos and audiobooks — entirely on your own machine.**

Story-Dubber is a local-first dubbing studio for Tamil. Feed it a Manhwa chapter URL, a folder of panel images, or a PDF/EPUB/DOCX/TXT book, and it extracts the dialogue, translates it to Tamil, synthesizes multi-character voices with emotion, and renders a finished MP4 (9:16, 16:9, or 1:1), an MP3 audiobook, and sentence-level SRT/VTT subtitle tracks.

No paid APIs. No cloud rendering. No API keys. Just Python, FFmpeg, a browser engine, and your GPU when it is available.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-1.0-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=white)
![FFmpeg](https://img.shields.io/badge/FFmpeg-required-007808?logo=ffmpeg&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?logo=windows&logoColor=white)
![License](https://img.shields.io/badge/license-not%20specified-lightgrey)

---

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [How It Works](#how-it-works)
- [Hardware Optimization](#hardware-optimization)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Windows Setup](#windows-setup)
- [Running the App](#running-the-app)
- [Optional Offline Engines](#optional-offline-engines)
- [Workspace Layout](#workspace-layout)
- [Render & Export Details](#render--export-details)
- [API Reference](#api-reference)
- [Troubleshooting](#troubleshooting)
- [Performance Tips](#performance-tips)
- [Responsible Use](#responsible-use)

---

## Overview

Most dubbing tools assume a fast cloud GPU and a subscription budget. Story-Dubber is built for the opposite environment: a Windows laptop with a 4 GB RTX 2050 and 16 GB of RAM. Every heavy stage runs locally and every model is loaded and unloaded on demand, so OCR, translation, and voice cloning never fight over the same VRAM.

The workflow mirrors a real dubbing studio:

1. **Extract** the script from manhwa panels or book chapters.
2. **Translate** it to Tamil, with a custom glossary for names and world-building terms.
3. **Cast** the lines to Male, Deep Male, Female, or Narrator voices, optionally cloning a voice from a reference clip.
4. **Render** a vertical, horizontal, or square video with burned-in Tamil subtitles, cinematic pan-and-zoom, and optional background music.
5. **Export** MP4, MP3, SRT, and VTT files side by side.

The frontend is a React studio UI. In production it is wrapped in a native **pywebview** desktop window, so the whole app feels like an installed program rather than a web page.

---

## Key Features

### Manhwa URL and Image Dubbing

- **Two-tier universal scraper** for chapter readers:
  - **Tier 1** parses static HTML from common themes (Madara, MangaStream/Themesia, Webtoons, Tapas, generic readers).
  - **Tier 2** launches headless Chromium through Playwright for React/Next.js SPAs, lazy-loaded readers, and anti-bot pages. Ads and trackers are blocked, the page is auto-scrolled, and large panel images are collected.
- Downloads panels with the browser context or a Referer-bearing session so CDN hotlink protection does not break the fetch.
- **Webtoons strip stitching**: long vertical webtoon panels are composed into strips with a coordinate map, so OCR text can be mapped back to the correct source region.
- **Image upload**: drag in JPG/PNG/WebP panels or a ZIP archive.
- **EasyOCR** extracts text with bounding boxes, sorted top-to-bottom, and keeps a normalized bubble center for each line.
- The renderer uses those centers to **pan the Ken Burns zoom toward the active speech bubble**, line by line.
- Extracted chapters are cached per URL in the workspace, so a re-run skips scraping and OCR.

### Book Dubbing (PDF, EPUB, DOCX, TXT)

- Chapter-aware parsing with `PyMuPDF` (PDF), `ebooklib` (EPUB), `python-docx` (DOCX), and plain text.
- Sentences are grouped into dialogue-sized chunks for natural pacing.
- Book mode renders on a dark gradient or an uploaded cover image, with Tamil subtitles centered in the frame.
- Speaker and emotion classification runs automatically on extracted blocks.

### Character Voice Profiles

- A per-workspace **Character Studio** (`characters.json`) stores reusable cast profiles.
- Each profile holds `name`, `role` (Male / Deep Male / Female / Narrator), `default_emotion`, `pitch`, `rate`, TTS `engine`, and optional `ref_audio_path` + `ref_text` for voice cloning.
- Assign a saved character to any line; the profile is expanded into that block before TTS.
- Upload a reference clip straight from the studio (`POST /api/characters/upload-sample`) to create a cloned voice.

### Emotion-Aware Tamil TTS

- Powered by **edge-tts** with Microsoft's Tamil neural voices:
  - Male / Narrator default: `ta-IN-ValluvarNeural`
  - Female default: `ta-IN-PallaviNeural`
- Emotion presets adjust pitch, rate, and volume per line: **Neutral, Excited, Angry, Sad, Whisper, Question**.
- Automatic emotion detection from text, with per-line and global overrides.
- Per-line pitch/rate controls (`+5Hz`, `-10Hz`, `+2%`, ...).
- **Experimental IndicF5 voice cloning** (`ai4bharat/IndicF5`) when CUDA and enough VRAM are available.
- **Offline fallback**: if edge-tts cannot reach the network, `pyttsx3` (Windows SAPI) synthesizes the line, with a PowerShell SAPI path as a second fallback.
- Every generated clip is validated (MP3 headers, WAV chunk sizes) before it reaches FFmpeg, so truncated files never enter the timeline.
- Every clip is **loudness-normalized** to a consistent EBU R128 level before mixing over music.

### Custom Name Glossary

- Save Tamil spellings for character names, places, and jargon in `glossary.json`.
- Terms are protected with placeholder tokens before translation and restored afterward, so Google Translate cannot mangle them.
- Works with both online and offline translation engines.

### Multi-Format Exports

- **MP4** in three aspect ratios: `9:16` vertical, `16:9` horizontal, and `1:1` square.
- **MP3** audiobook of the full merged narration.
- **SRT** and **VTT** sentence-level subtitle tracks timed to the exact audio durations.
- Burned-in subtitles use a bundled Tamil Unicode font (never boxes), with size and color controls.
- Subtitle tracks are written next to the video and copied alongside the MP3.
- Built-in ambient background music loops (`calm`, `action`, `suspense`) with independent volume control.

### Native Desktop Mode

- `launch_desktop.bat` starts a local FastAPI server and opens a **pywebview** window — no browser tab, no manual server juggling.
- The desktop launcher auto-builds the React frontend if `frontend/dist` is missing.
- A `/api/health` readiness probe prevents the window from opening before the backend is live.
- The same server can still run headless for browser/dev use.

---

## How It Works

```
 Manhwa chapter URL ──► scraper ─────────────┐
 Panel images / ZIP ──► EasyOCR ─────────────┤
 PDF / EPUB / DOCX ───► book parser ─────────┤
                                             ▼
                                     dialogue blocks
                                 (id, text, speaker, bubble)
                                             │
                                             ▼
                            translation (+ glossary protection)
                                             │
                                             ▼
                     per-block casting + emotion + prosody
                                             │
                                             ▼
               edge-tts / IndicF5 / offline SAPI  ──►  loudnorm
                                             │
                                             ▼
              MoviePy panels + subtitles + BGM + FFmpeg encode
                                             │
                                             ▼
                     MP4 (9:16 / 16:9 / 1:1) + MP3 + SRT + VTT
```

The backend exposes a JSON API and stores all generated artifacts inside the active workspace directory.

---

## Hardware Optimization

Story-Dubber is tuned for constrained GPUs, especially a **4 GB RTX 2050 with 16 GB RAM**.

### Sequential model unloading

`backend/model_manager.py` tracks one heavyweight model slot at a time across three categories:

| Kind | Model |
| --- | --- |
| `ocr` | EasyOCR reader(s) |
| `translator` | IndicTrans2 (when installed) |
| `tts_local` | IndicF5 voice cloning (when installed) |

Before loading a new model, `before_load()` checks free VRAM and unloads the previously active model if it belongs to a different kind or if memory is tight. Unloading drops references, calls `gc.collect()`, and invokes `torch.cuda.empty_cache()`, so a 4 GB card never has to host OCR, translation, and cloning simultaneously.

- Default minimum free VRAM for a new model: **1.2 GB**.
- IndicF5 is only attempted with **CUDA** and **3.0 GB free VRAM**; otherwise the line falls back to edge-tts.
- After each IndicF5 line, the cloned-voice model is released again, keeping peak memory bounded even though per-line latency is higher.
- edge-tts runs over the network on CPU and consumes no VRAM.

The UI shows live GPU/VRAM status from `GET /api/system-status`.

### NVENC acceleration with safe fallback

- On startup of a render, the backend probes `ffmpeg -encoders` for `h264_nvenc`.
- If present, video is encoded with **`h264_nvenc`** (`-preset p4 -rc vbr -cq 23`).
- If NVENC is listed but fails at runtime (for example, an outdated NVIDIA driver), the render automatically retries with **`libx264 -preset fast -crf 23`**.
- A failed NVENC attempt is remembered for the rest of the process, so subsequent renders skip the failing path instead of retrying it.

This gives you GPU speed when the driver supports it and a guaranteed CPU path when it does not.

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite 6, Tailwind CSS 4, lucide-react |
| Desktop shell | pywebview |
| Backend | Python 3.10+, FastAPI, Uvicorn |
| Manhwa scraping | requests, BeautifulSoup4, Playwright (Chromium) |
| Manhwa OCR | EasyOCR |
| Book parsing | PyMuPDF (`fitz`), EbookLib, python-docx |
| Translation | `deep-translator` (Google), MyMemory fallback, optional IndicTrans2 |
| Tamil TTS | edge-tts, optional IndicF5, pyttsx3 / Windows SAPI fallback |
| Audio analysis | mutagen, FFmpeg `loudnorm` |
| Video rendering | MoviePy + FFmpeg (`h264_nvenc` / `libx264`) |
| Imaging / subtitles | Pillow with bundled Noto Sans Tamil |

---

## Project Structure

```
Story-Dubber/
├─ backend/
│  ├─ main.py                 # FastAPI routes and static/workspace serving
│  ├─ model_manager.py        # VRAM tracking and sequential model unloading
│  ├─ character_manager.py    # Per-workspace character profiles
│  ├─ speaker_classifier.py   # Speaker + emotion inference
│  ├─ translator.py           # Online/offline translation, glossary, cache
│  ├─ tts_engine.py           # Multi-voice TTS, loudness normalization
│  ├─ video_maker.py          # MoviePy rendering, SRT/VTT, codec selection
│  ├─ extractors/
│  │  ├─ manhwa_scraper.py    # Universal chapter scraper (static + Playwright)
│  │  ├─ manhwa_ocr.py        # EasyOCR extraction and reading-order sorting
│  │  └─ book_parser.py       # PDF/EPUB/DOCX/TXT chapter and dialogue parsing
│  ├─ assets/
│  │  ├─ fonts/               # Noto Sans Tamil (bundled)
│  │  └─ bgm/                 # Generated ambient music loops
│  ├─ requirements.txt
│  └─ .venv/                  # Local virtual environment (not committed)
├─ frontend/
│  ├─ src/App.jsx             # Studio UI: script, cast, glossary, preview
│  ├─ src/main.jsx
│  ├─ src/styles.css
│  ├─ package.json
│  └─ dist/                   # Production build used by desktop mode
├─ output/                    # Default workspace for generated files
├─ desktop_app.py             # pywebview launcher + local Uvicorn server
├─ launch_desktop.bat         # Windows one-click desktop launcher
├─ start.bat                  # Dev launcher (backend + Vite)
├─ start.sh                   # Dev launcher (macOS/Linux)
└─ README.md
```

---

## Windows Setup

### Prerequisites

Install these once, then verify them in a new terminal.

- **Python 3.10+** (3.12 recommended)
- **Node.js 18+** (includes npm)
- **FFmpeg** on `PATH`
- **Git**

With `winget`:

```bat
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Gyan.FFmpeg
winget install Git.Git
```

Verify:

```bat
py --version
node --version
npm --version
ffmpeg -version
git --version
```

> FFmpeg is required for MP3 encoding, loudness normalization, WAV repair, and video muxing. If it is not on `PATH`, MoviePy's bundled `imageio-ffmpeg` is used as a fallback, but a system FFmpeg is strongly recommended.

### 1. Clone the repository

```bat
git clone https://github.com/SUSI-BALAN/Story-Dubber.git
cd Story-Dubber
```

### 2. Create the backend virtual environment

The project expects the virtual environment at `backend\.venv`.

```bat
py -m venv backend\.venv
backend\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

The first EasyOCR run downloads its detection/recognition weights automatically (internet needed once).

### 3. Install the Playwright Chromium browser

The scraper looks for browsers inside the venv. Point Playwright at the same folder the backend uses, then install Chromium:

```bat
set PLAYWRIGHT_BROWSERS_PATH=%CD%\backend\.venv\ms-playwright
backend\.venv\Scripts\playwright install chromium
```

PowerShell equivalent:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\backend\.venv\ms-playwright"
backend\.venv\Scripts\playwright install chromium
```

### 4. Install the frontend and build it

```bat
cd frontend
npm install
npm run build
cd ..
```

`launch_desktop.bat` will also run `npm run build` automatically if `frontend\dist\index.html` is missing, but installing dependencies up front avoids first-launch surprises.

### 5. Launch the desktop app

```bat
launch_desktop.bat
```

This starts Uvicorn on `127.0.0.1:8000`, waits for `/api/health`, then opens the Story-Dubber window in pywebview.

The desktop launcher uses `pythonw.exe`, so no console window stays open. To see backend logs during development, use the dev launcher instead.

---

## Running the App

### Desktop mode (recommended)

```bat
launch_desktop.bat
```

### Development mode

`start.bat` runs the FastAPI backend with `--reload` and the Vite dev server, then opens `http://localhost:5173`:

```bat
start.bat
```

Manual equivalent:

```bat
backend\.venv\Scripts\activate
python -m uvicorn backend.main:app --reload --port 8000
```

```bat
cd frontend
npm run dev
```

Open `http://localhost:5173`. The UI talks to the API at `http://127.0.0.1:8000` (override with `VITE_API_URL`).

### macOS / Linux development

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cd frontend && npm install && npm run build && cd ..
./start.sh
```

The offline Windows SAPI fallback is Windows-only; on other systems edge-tts or a local `indicf5` install is used.

---

## Optional Offline Engines

Story-Dubber works out of the box with online translation and edge-tts. These extras enable fully local operation where supported.

### IndicTrans2 (offline translation)

```bat
backend\.venv\Scripts\activate
python -m pip install torch transformers sentencepiece
```

**Local Offline** uses cached translation models and can optionally use a local Ollama server. Configure `STORY_DUBBER_LLM_PROVIDER=ollama`, `STORY_DUBBER_LLM_MODEL` with an installed tag, and `STORY_DUBBER_LLM_ENDPOINT=http://127.0.0.1:11434/api/generate`. Offline narration uses Ollama only when its loopback status endpoint reports cloud features disabled. The translation setting is independent of the voice engine.

### Project story memory

Open **Saved Projects → Story memory** to edit the project's approved chapter or scene summary, confirmed relationships, relevant events, and glossary. Save the project to keep those notes. Use **Reset memory draft** and save to clear the notes while keeping scripts and voice assignments.

Add aliases and a spoken name in the Characters drawer. Choose a character in a script row to confirm its identity and reuse its voice. Add profiles to the project's remembered cast if their names should be recognized before they are assigned to a line. The cast uses workspace voice profiles while the notes and glossary live in the individual project.

The context budget defaults to 800 Unicode characters and can be set from 0 to 2,000. It covers read-only notes and the previous source ending. The current page or panel and its glossary markers are separate. Matching uses character names, aliases, and glossary terms. Story notes provide context to the configured LLM, while conventional translation engines use protected glossary terms. Manual script edits set **Keep this narration when retranslating**. Clear that checkbox to regenerate a line.

### Low-memory mode

Use the **Low Memory** toggle in the header (or set `STORY_DUBBER_LOW_MEMORY=1`) on the 16 GB RAM / 4 GB VRAM target machine. It keeps one edge-TTS stream, uses one translation fallback worker, shrinks full-voice batches to 4 lines, unloads local voice models between lines, and releases cached translation memory after each request. Existing projects and settings are unchanged; the mode is off by default and does not relax the RAM/VRAM admission reserves.

### Narration benchmark

From the repository root, run each provider in a fresh process:

```powershell
.\backend\.venv\Scripts\python.exe -B backend/benchmark_narration.py
.\backend\.venv\Scripts\python.exe -B backend/benchmark_narration.py --provider opus
.\backend\.venv\Scripts\python.exe -B backend/benchmark_narration.py --provider indic
.\backend\.venv\Scripts\python.exe -B backend/benchmark_narration.py --provider ollama
```

The 24 synthetic cases include draft Tanglish references and reviewer notes. Use those notes to review facts, negation, voice, and fluency. Alternative translations are welcome. Heuristic acceptance measures formatting and detectable omissions. Provider runs isolate one engine, use cached or installed models, and report first-case time, later-case median, and sampled Python process RAM. Ollama server RAM is outside that process measurement.

### IndicF5 (voice cloning)

```bat
backend\.venv\Scripts\activate
python -m pip install indicf5
```

Requirements and notes:

- Needs CUDA and roughly **3 GB free VRAM** per load.
- The model is loaded per line and released immediately afterward to fit on 4 GB cards.
- If the package is missing, CUDA is unavailable, or VRAM is constrained, the line silently falls back to edge-tts.
- Upload a clean 5–15 second reference clip plus its transcript in Character Studio, then choose the **IndicF5 clone** engine for that character.

### Offline speech fallback

`pyttsx3` is included in `requirements.txt`. If edge-tts fails (offline network), Windows SAPI voices are used automatically; a PowerShell SAPI path catches headless/COM failures.

---

## Workspace Layout

Every extraction and render is written into a workspace. The default is `output/`; the UI can point at any folder.

```
<workspace>/
├─ audio/                  # line_0001.mp3 clips, final MP3, subtitle copies
├─ videos/                 # final MP4 + SRT + VTT
├─ uploads/                # uploaded books, images, samples
├─ scraped/                # downloaded manhwa panels and strips
├─ ocr_cache/              # chapter cache + translation_cache.json
├─ characters/
│  ├─ characters.json      # saved cast profiles
│  └─ samples/             # uploaded reference clips
├─ glossary.json           # custom Tamil name glossary
└─ translation_cache.json  # reused when running from output/ directly
```

Generated files are served from `/output/...`; files in other registered workspaces are served through `/api/workspace-file?path=...`.

---

## Render & Export Details

### Outputs

For an `output_name` of `kadhai-studio`:

| File | Location | Notes |
| --- | --- | --- |
| `kadhai-studio.mp4` | `<workspace>/videos/` | H.264 + AAC |
| `kadhai-studio.mp3` | `<workspace>/audio/` | Merged narration + BGM |
| `kadhai-studio.srt` | `<workspace>/videos/` and `/audio/` | Sentence-level subtitles |
| `kadhai-studio.vtt` | `<workspace>/videos/` and `/audio/` | WebVTT subtitles |

### Video

- Aspect ratios: `9:16` → 1080×1920, `16:9` → 1920×1080, `1:1` → 1080×1080.
- Manhwa mode: panel with Ken Burns zoom and bubble-focused panning.
- Book mode: dark gradient or cover image with centered subtitles.
- Subtitle size presets: `small`, `medium`, `large`; colors: `white`, `yellow`, `cyan`, or hex.
- Encoder: `h264_nvenc` when available, otherwise `libx264 -preset fast -crf 23`, with automatic runtime fallback.

### Audio

- Per-line synthesis, validation, and conversion to MP3.
- **Loudness normalization** on every clip: `loudnorm=I=-16:TP=-1.5:LRA=11` (EBU R128, −16 LUFS integrated, −1.5 dBTP true peak).
- Optional synthesized BGM (`calm`, `action`, `suspense`) mixed beneath the narration at a user-set level.
- Exact duration probing: WAV headers are repaired; MP3 duration comes from `mutagen` with a MoviePy fallback.

### Subtitles

- One cue per dialogue block, timed from cumulative audio durations.
- Tamil text is written as UTF-8 with no BOM.
- `SRT` uses `HH:MM:SS,mmm`; `VTT` uses `HH:MM:SS.mmm` and a `WEBVTT` header.

---

## API Reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Readiness probe (`{"status": "healthy"}`) |
| `GET` | `/api/system-status` | GPU name, VRAM usage, active model, available engines |
| `POST` | `/api/extract/manhwa` | Multipart: `chapter_url` or `files` (images/ZIP), `source_language`, `workspace_dir`, `force_refetch` |
| `POST` | `/api/extract/book` | Multipart: one `file` (`.pdf`, `.epub`, `.docx`, `.txt`) |
| `POST` | `/api/translate` | JSON: `blocks`, `engine` (`online` / `indictrans2`), `workspace_dir` |
| `POST` | `/api/preview-voice` | JSON: `text`, `speaker`, `emotion`, `pitch`, `rate`, `engine`, reference clip |
| `POST` | `/api/render` | JSON: `blocks`, `mode`, `aspect_ratio`, subtitle/BGM options, `workspace_dir` |
| `GET` / `POST` | `/api/glossary` | Load or save `glossary.json` for a workspace |
| `GET` / `POST` | `/api/characters` | List or upsert character profiles |
| `DELETE` | `/api/characters/{id}` | Remove a character |
| `POST` | `/api/characters/upload-sample` | Upload a cloning reference clip |
| `POST` | `/api/upload/cover` | Upload a book cover image |
| `POST` | `/api/select-folder` | Native folder picker (desktop) |
| `GET` | `/api/workspace-file?path=...` | Serve files from a registered workspace |

`POST /api/render` returns:

```json
{
  "video_url": "...",
  "audio_url": "...",
  "srt_url": "...",
  "vtt_url": "...",
  "video_path": "...",
  "audio_path": "...",
  "srt_path": "...",
  "vtt_path": "...",
  "workspace_dir": "..."
}
```

Interactive API docs are available at `http://127.0.0.1:8000/docs` while the backend runs.

---

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `backend\.venv` not found | Create it with `py -m venv backend\.venv`, then install requirements |
| `uvicorn` or Python packages missing | Activate the venv and run `python -m pip install -r backend\requirements.txt` |
| `ffmpeg` not found | Install FFmpeg with winget and reopen the terminal so `PATH` updates |
| Frontend window is blank or outdated | Rebuild with `cd frontend && npm run build` |
| Tamil subtitles show as boxes | Confirm `backend/assets/fonts/NotoSansTamil-Regular.ttf` exists, or install Noto Sans Tamil / Nirmala UI |
| Scraper fails with “browser not found” | Re-run the Playwright install with `PLAYWRIGHT_BROWSERS_PATH` set as shown above |
| edge-tts fails / no audio | Check internet; offline fallback uses Windows SAPI, so ensure at least one system voice is installed |
| NVENC errors during render | Expected on old drivers; the app retries with `libx264`. Updating the NVIDIA driver restores GPU encoding |
| CUDA out of memory | Close other GPU apps; IndicF5 needs ~3 GB free. It falls back to edge-tts when memory is tight |
| Port 8000 already in use | Stop the other process or change `PORT` in `desktop_app.py` |
| SSL / certificate errors from translation | `pip-system-certs` is included to use the Windows certificate store |
| Translation rate-limited | Story-Dubber falls back to MyMemory and caches results; retry later for Google |

---

## Performance Tips

- Prefer the **desktop launcher** for everyday use; it avoids running both a Vite dev server and a production build.
- For a 4 GB GPU, keep browser tabs and games closed while rendering — VRAM is the scarce resource.
- Use **9:16** or **1:1** for shorts; they render fewer pixels than 16:9 and encode faster.
- Prefer **edge-tts** for long chapters (CPU/network) and reserve **IndicF5** for short, character-heavy scenes.
- Extracted chapters and translations are cached; re-running a project only regenerates changed stages.
- Building the frontend once and using the desktop app removes Vite's on-the-fly transform cost.

---

## Responsible Use

Story-Dubber is a local tool for personal, educational, and accessibility-focused dubbing.

- Only download or process content you have the right to use.
- Respect the terms of service of every site you scrape and the copyright of every author and publisher.
- Do not redistribute copyrighted manhwa or books, or cloned voices of real people, without permission.
- The project does not bundle or resell any third-party content or API keys.

This repository does not currently ship a `LICENSE` file. Add one before distributing the project publicly.
