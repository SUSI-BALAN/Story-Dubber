# Manual Editor Status

## Current State

The manual editor is implemented in both backend and frontend:

### Backend Support
| Feature | Status | Evidence |
|---------|--------|----------|
| editor_mode (auto/manual) | Present | `RenderRequest.editor_mode`, `_normalize_editor_mode` in `video_maker.py:406` |
| custom_duration per block | Present | `_item_duration` in `video_maker.py:440`; `BLOCK_FIELDS` in `project_manager.py:28` |
| zoom_preset per block | Present | `ZOOM_PRESETS` in `video_maker.py:69`; `BLOCK_FIELDS` in `project_manager.py:28` |
| center_x/center_y focus | Present | `_block_focus` in `video_maker.py:245`; `BLOCK_FIELDS` in `project_manager.py:28` |
| include_silent_panels | Present | `RenderRequest.include_silent_panels`; `_panel_sequence` in `video_maker.py:507` |
| silent_duration | Present | `RenderRequest.silent_duration`; `_normalize_silent_duration` in `video_maker.py:430` |
| Panel reorder | Present | `_ordered_manhwa_blocks` sorts by panel_index (`video_maker.py:494`) |
| Split/trim | Present | `splitSelected` and `stepDuration` in frontend; `custom_duration` backend |
| Silent-beat removal | Present | `deleteSilentBeat` in frontend; `include_silent_panels=False` backend |
| Undo/redo | Present | `undoRef`/`redoRef` in frontend (`App.jsx:389-402`) |
| Autosave | Present | Project saved after each batch in `generate-full-voice` (`main.py:1269`) |
| Save/reopen | Present | `project_manager.py` atomic writes; tested via `test_project_editor.py` |
| Character voice assignment | Present | `VOICE_ROLES` (`App.jsx:22`); character engine presets (`App.jsx:30`) |
| Subtitle styling | Present | size, color, style_preset (`App.jsx:603`) |

### Frontend Support (App.jsx)
| Feature | Status | Evidence |
|---------|--------|----------|
| Visual story timeline | Present | `StoryTimeline` component (`App.jsx:130, 952`) |
| Segment duration adjustment | Present | `stepDuration`, `onResizeStart` (`App.jsx:711-727`) |
| Segment split | Present | `splitSelected` (`App.jsx:668-687`) |
| Silent beat deletion | Present | `deleteSilentBeat` (`App.jsx:952`) |
| Undo/redo | Present | `undo`/`redo` with 50-entry history (`App.jsx:389-402`) |
| Camera focus / zoom preset | Present | Dropdown per block (`App.jsx:963`) |
| Duration override | Present | Number input per block (`App.jsx:964`) |
| Editor mode toggle | Present | auto/manual (`App.jsx:779`) |
| Voice role selection | Present | `VOICE_ROLES` = Male, Deep Male, Female, Narrator (`App.jsx:22`) |
| Audio preview (individual) | Present | Play button per segment (`App.jsx`) |
| Audio preview (complete) | Present | Full voice track via `/api/generate-full-voice` |
| Timeline audio move/trim | Present | `onResizeStart`, drag handlers (`App.jsx:711-727`) |

## Runtime Verification

| Test | Status | Evidence |
|------|--------|----------|
| `test_project_editor.py` | PASS | project save/reload, manual/automatic timing, MP4/MP3/SRT/VTT, FFmpeg media decode |
| `test_e2e_small.py` | PASS | five-panel real pipeline with saved/reopened timeline data |
| `test_studio_upgrades.py` | PASS | character profiles, glossary, render MP4/MP3/SRT/VTT |
| Native pywebview GUI interaction | NOT TESTED | GUI automation unavailable in this session |

## Manual Test Procedure (GUI automation unavailable)

Since native pywebview window interaction cannot be automated, the following manual test procedure should be followed by an operator:

### 1. Application launch and shutdown
- Run `.\launch_desktop.bat` — pywebview window opens, FastAPI backend starts on :8000
- Verify `/api/health` returns HTTP 200
- Close the window — verify backend process terminates (no orphaned uvicorn/FFmpeg)

### 2. Open an existing project
- Click "Open Project" or load a workspace with `project.json`
- Verify panels load in timeline order with original text, Tamil text, speaker assignments

### 3. Select and preview individual panels
- Click on a panel in the timeline — verify it becomes selected (highlighted)
- Click "Preview Audio" on a panel — verify `/api/preview-voice` plays the panel's audio clip

### 4. Reorder panels
- Drag a panel to a new position in the timeline — verify panel_index updates
- Verify render output respects new order (`_ordered_manhwa_blocks` sorts by panel_index)

### 5. Change panel duration
- Edit the duration number input on a panel block — verify `custom_duration` is set
- Verify render uses the custom duration (`_item_duration` in video_maker.py)

### 6. Edit dialogue
- Click on a panel's text field — edit the `original_text`
- Click "Translate" — verify `tamil_text` updates via `/api/translate`
- Verify glossary terms are preserved (placeholder protection in translator.py)

### 7. Change character voice
- Open the voice dropdown on a panel — select Male/Deep Male/Female/Narrator
- Verify `speaker` field updates on the block
- Verify character profile is persisted (`/api/characters`)

### 8. Preview individual audio
- Click play on a panel segment — verify audio plays via `/api/preview-voice`
- Verify pitch/rate adjustments are applied per character engine

### 9. Preview complete audio
- Click "Generate Full Voice" — verify `/api/generate-full-voice` produces merged audio
- Verify all panel clips are concatenated in timeline order

### 10. Move and trim audio on timeline
- Drag segment edges to resize — verify `stepDuration` updates `custom_duration`
- Drag segment to reposition — verify panel reordering

### 11. Edit subtitles
- Open subtitle settings — change size, color, style_preset
- Verify SRT/VTT sidecars are generated with correct styling

### 12. Undo and redo
- Click Undo (Ctrl+Z) — verify last change is reverted (50-entry history)
- Click Redo (Ctrl+Y) — verify change is reapplied

### 13. Autosave and reopen
- Make changes to a project — verify autosave after each TTS batch
- Close and reopen the project — verify all edits are preserved (`project.json` atomic writes)

### 14. Export and play the edited video
- Click "Export Video" — verify `/api/render` produces MP4 with h264 video + aac/mp3 audio
- Verify FFprobe confirms valid streams
- Play the MP4 in a media player — verify video and audio are synchronized

## Known Gaps

- Adding arbitrary new source panels to an existing project not established
- Full independent audio-track editing not established (only per-block audio_path)
- Frontend component-level separation not found (single ~1100-line App.jsx)
- No frontend lint or test command in `package.json`
- Video preview before export not implemented (only audio preview via `/api/preview-voice`)
- Autosave is batch-based (per TTS batch), not continuous
- Native GUI interactions (click, drag, keyboard shortcuts) verified in code but not via automation

## Files

- `frontend/src/App.jsx` — Manual editor UI (~1100 lines)
- `backend/video_maker.py` — Render respects editor_mode, custom_duration, zoom_preset, silent panels
- `backend/project_manager.py` — Project manifest persistence with all block fields
- `backend/main.py` — API routes for translate, preview-voice, generate-full-voice, render, characters
