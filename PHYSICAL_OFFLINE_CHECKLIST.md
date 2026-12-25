# Physical offline acceptance checklist

This checklist is for a person at the target Windows 11 machine. The Task 09 process-level socket block is separate evidence and does not complete this checklist.

1. Confirm that the required OPUS-MT, EasyOCR and MMS Tamil models are already cached. Do not download or install anything during the test.
2. Disconnect **both Wi-Fi and Ethernet** physically or disable both adapters. Record the time and adapter status. Do not proceed while either route is connected.
3. Start the existing desktop launcher. Open the original two-page PDF and three-panel project under `output/task09_live`.
4. Run one fresh OPUS translation and one fresh MMS Tamil narration line with offline mode selected. Record the provider shown by the app, elapsed time, and output paths.
5. Save the project, close the application, restart it while still disconnected, and reopen it. Verify approved narration, glossary, voice settings, and completed audio clips are retained.
6. Render a short MP3 and MP4 while disconnected. Decode or play both, inspect Tamil subtitles, and confirm page/panel timing. Record first-run and restart/reuse counts separately.
7. Attempt an uncached offline model operation only if a safe disposable test is available. It must fail clearly without trying external network access or replacing prior exports.
8. Record pass/fail evidence, then restore normal adapter settings. Mark physical offline acceptance complete only after steps 2 through 6 have been observed on the machine.
