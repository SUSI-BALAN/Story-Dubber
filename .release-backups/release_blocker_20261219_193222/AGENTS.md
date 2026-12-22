# Project: Tamil Story Dubber (Manhwa & Books to Tamil Dubbed Video)

## Core Goal
Build a 100% free, zero-cost web application that converts Manhwa (images or chapter URLs) and Books (PDF, EPUB, DOCX, TXT) into Tamil-dubbed MP4 videos and MP3 audiobooks with customizable Male, Female, and Narrator voice tones.

## Strict Constraints
- ZERO paid APIs, ZERO paid subscriptions, ZERO API keys required.
- All processing must run locally via Python + FFmpeg + React.

## Tech Stack
- **Frontend:** React (Vite) + Tailwind CSS (`frontend/`)
- **Backend:** Python 3.10+ with FastAPI + Uvicorn (`backend/`)
- **Manhwa Scraper:** `playwright` or `beautifulsoup4` + `requests`
- **Manhwa OCR:** `easyocr` (extracts text + bounding boxes sorted top-to-bottom by Y-coordinate)
- **Book Parser:** `pymupdf` (`fitz`), `ebooklib`, `python-docx`
- **Translation:** `deep-translator` (GoogleTranslator target='ta')
- **Tamil TTS:** `edge-tts`
  - Male default: `ta-IN-ValluvarNeural`
  - Female default: `ta-IN-PallaviNeural`
  - Support custom `pitch` (e.g., `+5Hz`, `-10Hz`) and `rate` (e.g., `+5%`, `-5%`) per dialogue block.
- **Video & Audio Rendering:** `moviepy` + system `ffmpeg` (supports 9:16 vertical and 16:9 horizontal MP4 + MP3 export).

## Folder Structure
- `backend/main.py` — FastAPI routes (`/api/extract/manhwa`, `/api/extract/book`, `/api/translate`, `/api/generate-video`)
- `backend/extractors/manhwa_ocr.py` — Image text extraction & reading-order sorting
- `backend/extractors/manhwa_scraper.py` — Online URL image fetcher
- `backend/extractors/book_parser.py` — PDF/EPUB/TXT/DOCX chapter & dialogue chunker
- `backend/translator.py` — Batch translation to Tamil
- `backend/tts_engine.py` — Multi-voice Tamil audio generator via `edge-tts`
- `backend/video_maker.py` — Panel/subtitle video assembly with Tamil font support
- `frontend/src/App.jsx` — Mode switcher (Manhwa vs. Book), Script & Voice Tone Editor, Video Previewer
- `output/` — Generated audio chunks and final `.mp4` / `.mp3` files

## Coding Rules
1. Always ensure Tamil Unicode fonts (e.g., `Noto Sans Tamil` or system Tamil font) are configured when rendering text/subtitles in MoviePy/FFmpeg so Tamil script never renders as boxes.
2. Keep modular files—do not put all logic in `main.py`.
3. Provide clear progress status or JSON responses for frontend polling during video generation.