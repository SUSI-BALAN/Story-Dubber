# Safe Render Guide

This guide reflects the measured draft-render runs on the current ASUS TUF A15. It does not promise that every source or full-quality export will use the same resources.

## Before processing

1. Launch one app instance from the repository's `launch_desktop.bat` or `launch_browser.bat`.
2. Open `/api/resource-status` or use the UI status indicators. The observed idle baseline was about 7.9 GiB available RAM, 3.2 GiB free VRAM, and 31 GiB free disk; your live values will differ.
3. Use a project-specific workspace with enough free disk for source images, per-line audio, segment cache, and final exports.
4. Confirm source media opens and is not the only copy of important content.

## Staged run procedure

- Start with one panel, then five panels. Inspect OCR order, Tamil script, voices, subtitles, and playback.
- Review the five-panel result before trying 15 panels. The latest five-panel real pipeline peaked at 8.86 GiB whole-system RAM use and 1.26 GiB GPU memory use during approximately one-second sampling.
- Use draft mode for 15, 30, and 60 panel scale checks. Sequential FFmpeg draft runs completed at these sizes with minimum whole-system available RAM above 7 GiB.
- Run the full-resolution project only after the staged checks pass, there is ample disk space, and the content's generated outputs have a safe destination.
- A 218-panel render has not been performed. Review this report and explicitly approve that full render before starting it.

## Stop conditions

Stop the current job through its Cancel control when available if RAM approaches the 4 GiB reserve, GPU memory becomes critical, free disk approaches 2 GiB, the application stops responding, FFmpeg hangs, or Windows reports driver errors. Do not relaunch the same failing workload repeatedly. Preserve the project workspace and logs for diagnosis.

## What this audit verified

- One-panel and two-panel real FFmpeg exports through existing integration checks.
- A five-panel end-to-end export with real OCR, online translation, Edge TTS, project persistence, and FFmpeg stream decoding.
- Draft rendering of 15, 30, and 60 generated fixture panels; segments are sequential.
- Live render cancellation through `/api/render-cancel`.

Direct `ffprobe` was not available. FFmpeg decoded the produced audio/video streams, which confirms decodability but is not a substitute for a full ffprobe metadata report.
