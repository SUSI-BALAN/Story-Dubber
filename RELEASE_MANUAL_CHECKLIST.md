# Manual release gates

Record operator, date, machine, evidence paths, and PASS/FAIL for each gate.

1. **Physical offline:** Confirm both Wi-Fi and Ethernet are disconnected; follow `PHYSICAL_OFFLINE_CHECKLIST.md`; run fresh and restart cases separately; reconnect only after recording results.
2. **Native PyWebView:** Launch `launch_desktop.bat` without a preexisting server. Verify session authentication, startup and normal window close, clipboard, folder picker, audio/video playback, project save/reopen, and backend child-process cleanup. Record any log or process evidence.
3. **Bilingual narration:** A Tamil/English reviewer checks every approved page and panel against its original for omissions, negation, numbers, names, glossary terms, speaker intent, natural spoken Tamil/Tanglish, and TTS pronunciation. Correct and re-approve failed lines before export.
