# Manual Editor Acceptance

## Current result

Reviewed 2026-12-19 20:23 Asia/Kolkata: still no callable `node_repl`/`@oai/sky` Windows GUI runtime, so no app window interaction was performed in this review.

**BLOCKED / NOT TESTED — native GUI.** The computer-use skill requires a `node_repl` + `@oai/sky` runtime. No `node_repl` tool is available in this session, so there is no authorized way to observe or operate the Windows desktop here. API tests and source inspection are not GUI acceptance. No pywebview window was launched in this run.

The GUI fixture contains five copies of existing source panels and a ZIP archive:

- Fixture folder: `D:\AI ass\tamil-story-dubber\.release-backups\release_blocker_20261219_193222\gui-fixtures`
- Archive: `gui-chapter-5.zip`
- Five PNG files: `panel_001.png` through `panel_005.png`
- The original panel files in `output\scraped` were left unchanged.

## User-run procedure

Use a normal Windows desktop session. Run one Story-Dubber instance and one heavy operation at a time. This procedure uses only the five-panel ZIP fixture; do not select the 218-panel chapter.

1. **Launch and shutdown**
   - From the project folder run `.\launch_desktop.bat` in PowerShell.
   - Confirm the Kadhai Studio window appears and loads without an error banner. Check `http://127.0.0.1:8000/api/health` in a browser if needed.
   - Close the app with its window close button after the other checks. Wait for shutdown, then confirm the health endpoint no longer responds before relaunching.

2. **Import images**
   - Choose **Manhwa dubbing**.
   - Click the panel upload area and select the five `panel_00*.png` files in `gui-fixtures`.
   - Click **Extract script**. Record whether all five panels appear and any OCR errors.

3. **Import a chapter archive**
   - Click the UI's **Reset** control for a clean import after recording the image-import result; do not overwrite another saved project.
   - Use **Browse** in the upload area and select `gui-chapter-5.zip`.
   - Click **Extract script** and record panel count/order and errors.

4. **Navigate and edit dialogue**
   - Select each panel in the panel/script list and verify the selected image and row change together.
   - Edit **Original text** and **Tamil translation** on one test row; verify the edit remains visible after selecting another row and returning.

5. **Change character voice and preview audio**
   - Change a row’s speaker/voice preset to another available role; verify it remains selected.
   - Click the row’s play button for individual audio preview and confirm audible playback.
   - Click **Generate All Voices** and play the resulting track. Record any network or voice-engine error. (Edge TTS requires internet; use an installed local voice engine if testing while disconnected.)

6. **Reorder panels**
   - In manual timeline mode, try the visible drag/reorder affordance for two adjacent panels and confirm both panel labels and order change.
   - If the UI exposes no reorder affordance or dragging only changes duration, record **FAIL — reorder control not available/working**. Do not edit project JSON to simulate a GUI pass.

7. **Change duration; move and trim audio**
   - Drag a panel timeline’s right edge to change its duration; verify the displayed duration changes and undo restores it.
   - Try dragging the segment body to move its audio position, then trim an edge. Record each result separately. If no body-move affordance exists, record **FAIL — audio move unavailable**; do not infer from duration resizing.

8. **Edit subtitles**
   - Change subtitle size and color in the visible subtitle controls. Export a short MP4 and inspect whether the output reflects both choices.

9. **Undo and redo**
   - Make one reversible text or timeline edit. Click **Undo**, verify it reverts, then **Redo**, verify it returns.

10. **Autosave and reopen**
    - Save the test project with a unique title such as `Manual Acceptance 5 Panel`.
    - Make another edit. Wait for any autosave indicator or save behavior; record whether it saves without pressing Save.
    - Close the project/app, reopen Story-Dubber, use the saved-project list’s **Load**, and verify the saved edits, voice choice, and panel order. Record separately whether the unsaved follow-up edit survived.

11. **Export and play the MP4**
    - Export the five-panel project. Confirm the app reports completion and opens/provides the MP4 path.
    - Open that MP4 in a desktop media player, let it play from start to end, and confirm picture, Tamil subtitles, audible speech, and sync. Record player name and any glitches.

12. **Shutdown**
    - Close the app window. Confirm the backend health endpoint stops responding and relaunch once to confirm clean startup, then close it again.

## Record actual observations

Fill a separate status for each row after the user-run session. Do not convert API evidence into a GUI PASS.

| Interaction | Status (PASS / FAIL / NOT TESTED) | Observed result / evidence |
|---|---|---|
| Launch | NOT TESTED | |
| Shutdown | NOT TESTED | |
| Import separate images | NOT TESTED | |
| Import ZIP chapter | NOT TESTED | |
| Navigate panels | NOT TESTED | |
| Edit dialogue | NOT TESTED | |
| Change character voice | NOT TESTED | |
| Preview individual audio | NOT TESTED | |
| Preview full audio | NOT TESTED | |
| Reorder panels | NOT TESTED | |
| Change panel duration | NOT TESTED | |
| Move audio | NOT TESTED | |
| Trim audio | NOT TESTED | |
| Edit subtitles | NOT TESTED | |
| Undo | NOT TESTED | |
| Redo | NOT TESTED | |
| Autosave | NOT TESTED | |
| Save and reopen project | NOT TESTED | |
| Export MP4 | NOT TESTED | |
| Play final MP4 in a player | NOT TESTED | |
| Clean relaunch after shutdown | NOT TESTED | |

API and automated evidence remains in `TEST_RESULTS.md`; it is separate from this GUI table.
