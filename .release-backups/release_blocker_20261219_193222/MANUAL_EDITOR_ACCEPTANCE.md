# Manual Editor Acceptance

## Status: NOT TESTED (native GUI)

The pywebview desktop window was not launched and interacted with in this acceptance run. Source inspection, API integrations, and project-editor tests do not constitute GUI acceptance.

| Requested interaction | Status | Evidence / limitation |
|---|---|---|
| Import a chapter | PARTIALLY VERIFIED | Backend import tested by Phase 1/E2E tests; not performed in the pywebview window. |
| Navigate between panels | NOT TESTED | Requires actual window interaction. |
| Edit dialogue | PARTIALLY VERIFIED | Project editor persistence/API tests passed; native field editing not exercised. |
| Change character voice | PARTIALLY VERIFIED | Studio API profile assignment passed; native dropdown not exercised. |
| Preview audio | PARTIALLY VERIFIED | Real API voice preview passed in small E2E; playback control in native UI not exercised. |
| Reorder panels | NOT TESTED | Not dragged in the GUI. |
| Adjust panel duration | PARTIALLY VERIFIED | Backend manual timing/render test passed; native timeline input not exercised. |
| Move and trim audio | NOT TESTED | Timeline drag and trim not exercised in a window. |
| Edit subtitles | PARTIALLY VERIFIED | SRT/VTT exports passed; native subtitle controls not exercised. |
| Undo and redo | NOT TESTED | Keyboard/button behavior not exercised. |
| Autosave | PARTIALLY VERIFIED | Save/reopen and batch persistence passed; continuous GUI autosave not established. |
| Close and reopen project | PARTIALLY VERIFIED | API/fresh-process project reopen passed; desktop window close/reopen not performed. |
| Export and play final video | PARTIALLY VERIFIED | Small E2E export decoded successfully; no manual playback in a media player. |

Prior and current regression evidence is in `TEST_RESULTS.md`. Complete all interactions in the desktop window and update this table with observed results before claiming GUI acceptance.
