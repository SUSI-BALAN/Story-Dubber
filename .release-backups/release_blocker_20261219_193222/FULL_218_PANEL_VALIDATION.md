# FULL 218-PANEL VALIDATION REPORT

- **Machine:** ASUS TUF Gaming A15 FA506NFR · Ryzen 7 7435HS · 16 GB DDR5 · RTX 2050 4 GB
- **Timestamp (UTC):** 2026-12-19T12:32:11+00:00
- **Approved by:** user
- **FFmpeg available:** True
- **FFprobe available:** True

## Precondition Verification

- Previous 60-panel test passed: True
- Evidence: TEST_RESULTS.md: test_render_15panel.py 60 — PASS at 60 panels
- Backups verified: True (panels: 224, audio: 859)
- Disk before: 30.85 GB free of 149.34 GB total
- Sufficient disk: True
- Resource manager operational: True
- Render admission: True (ok)

## Baseline Metrics (Before Render)

- RAM available: 7.07 GB / 15.82 GB total (55.3% used)
- CPU: 8.9%
- VRAM: 0.77 GB used / 4.0 GB total (3.23 GB free)
- Disk free: 30.85 GB
- Warnings: []

## Render Configuration

- Panels requested: 218
- Panels with images: 218
- Panels with audio: 217
- Silent panels (no audio): 1 — [1]
- Draft mode: False (full resolution 1080x1920)
- Aspect ratio: 9:16
- Silent panels included: True

## Render Results

- Render started: 2026-12-19T12:32:22+00:00
- Render duration: 17.717 seconds
- Render OK: True
- Render error: None
- Completed panels: 218

## Peak Resource Usage (During Render)

- Peak system RAM used: 9.68 GB
- Minimum available RAM: 6.14 GB
- Peak GPU VRAM used: 0.77 GB
- Peak CPU: 16.0%
- Monitor samples: 17

## Disk Space (After Render)

- Total: 149.34 GB
- Used: 118.5 GB
- Free: 30.85 GB
- Delta: -0.0 GB

## FFmpeg Errors

- None

## Output Validation

- Video file exists: True
- Audio file exists: True
- Video path: D:\AI ass\tamil-story-dubber\output\videos\full_218_panel_chapter.mp4
- Video size: 74.01 MB (77605362 bytes)
- Audio path: D:\AI ass\tamil-story-dubber\output\audio\full_218_panel_chapter.mp3
- Audio size: 0.2 MB (211546 bytes)
- FFprobe video OK: True
- FFprobe audio OK: True
- Video streams: 1
- Audio streams: 1
- Has valid video stream: True
- Has valid audio stream: True
- Video codec: h264 (1080x1920, 3451600/143817 fps)
- Audio codec: aac (44100 Hz, 2 ch)
- Container: mov,mp4,m4a,3gp,3g2,mj2
- Duration (format): 359.565714 s
- Duration (video stream): 359.5425 s
- Duration (audio stream): 359.565714 s
- Playable: True

## Project Persistence

- Project ID: full-218-panel-chapter
- Project saved: True
- Project block count: 218
- Project reopened: True
- Reopened block count: 218
- Project data preserved: True

## Translation / Script Availability

- Translation cache preserved: True
- Previous downloads preserved: True
- No source images, audio, scripts, or exports deleted: True

## Overall Assessment

- All validation checks passed: True

**STATUS: PASSED — Full 218-panel render completed and validated.**
