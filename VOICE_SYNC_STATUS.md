# Voice and Panel Synchronization Status

## Current State

Voice-panel synchronization is implemented across the backend pipeline:

| Feature | Status | Evidence |
|---------|--------|----------|
| Dialogue-to-panel association | Present | `panel_index` on blocks; `_panel_sequence` orders by panel_index |
| Character-to-voice assignment | Present | `character_id` → `_apply_character_profiles` → speaker/pitch/rate/engine |
| Audio duration and timeline placement | Present | `duration` from TTS; `_item_duration` computes segment duration |
| Silent panel support | Present | `include_silent_panels`; silent panels hold for `silent_duration` (1.8s default) |
| Individual voice preview | Present | `/api/preview-voice` with Edge TTS and offline engines |
| Full-project audio preview | Present | `/api/generate-full-voice` with chunked batching |
| Audio regeneration without losing edits | Present | Project manifest preserves blocks; TTS re-generation updates audio_path |

## Runtime Verification

- `test_e2e_small.py` — PASS: five-panel real pipeline with real voices, panel-specific audio, saved/reopened timeline
- `test_studio_upgrades.py` — PASS: one real FFmpeg render with deterministic TTS/translation fixtures
- `test_project_editor.py` — PASS: manual/automatic timing, MP4/MP3/SRT/VTT, FFmpeg media decode

## How Synchronization Works

1. Blocks are ordered by `panel_index` via `_ordered_manhwa_blocks` (`video_maker.py:494`)
2. `_panel_sequence` (`video_maker.py:507`) produces ordered `(block, audio)` items:
   - Panels with audio play their lines for exact audio duration
   - Panels without audio become silent beats (1.8s default)
   - Gaps between referenced panel numbers are filled with silent panels
3. Each segment renders with `zoompan` + `drawtext` subtitles timed to the audio duration
4. Segments are merged with `-f concat -c copy` (zero re-encode)

## Character Voice Assignments

- `speaker` field on each block determines the TTS voice
- Character profiles (`/api/characters`) map `character_id` to role, pitch, rate, engine, ref_audio
- `_apply_character_profiles` (`main.py:914`) expands character references into voice fields
- Default speaker is "Narrator" when no character is assigned

## Known Gaps

- Dialogue audio overlap prevention not explicitly implemented (relies on sequential segment rendering)
- Longer chapter timing beyond five panels not verified at GUI level
- Audio regeneration after manual edits tested only via project save/reload, not live editor
