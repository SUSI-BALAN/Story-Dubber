# Story-Dubber Narration Benchmark Report (Task 04)

Date: 2026-12-23. Mode: read-only evaluation; no model downloads, installs, commits, or source changes.

## 1. Hardware and software

- **Operating system:** Microsoft Windows 11 Home Single Language, version 10.0.26100, 64-bit.
- **CPU:** AMD Ryzen 7 7435HS; **8 physical cores / 16 logical CPUs**.
- **RAM:** **15.82 GiB total**; **3.85 GiB available** at measurement (varies around 3.4-4.0 GiB while background apps run).
- **GPU:** NVIDIA GeForce RTX 2050; **4096 MiB VRAM total**; baseline `nvidia-smi` free VRAM ~**2831-2922 MiB** (about 1.0-1.1 GiB used by desktop/background apps before tests).
- **CUDA:** available (`torch 2.14.1+cu126`, CUDA 12.6; `torch.cuda.is_available() == True`).
- **Disk:** C: ~33.4 GB free; D: ~31.1 GB free (`shutil.disk_usage('.')` free ~31.12 GiB).
- **Python environment:** Python 3.13.7 in `backend/.venv`; relevant packages: transformers 4.57.6, sentencepiece 0.2.3, ctranslate2 4.9.3, sacremoses 0.1.1, deep-translator 1.11.4, psutil 7.2.2. `accelerate`, `argostranslate`, and Python `ollama` package are not installed.

## 2. Installed and cached models

### Hugging Face cache

| Cached repo | Size | Role | Availability |
|---|---:|---|---|
| `Helsinki-NLP/opus-mt-en-dra` | 0.577 GB | English -> Indic (Tamil) translation | Available; benchmark ran |
| `ai4bharat/indictrans2-en-indic-dist-200M` | not cached | English -> Indic translation | **NOT TESTED** (`Model config missing from local cache`) |
| `facebook/mms-tts-tam` | 0.135 GB | Tamil TTS | Cached, not part of this translation benchmark |
| `Systran/faster-distil-whisper-medium.en` | 0.738 GB | English ASR | Cached, not part of this translation benchmark |
| `vikhyatk/moondream2` | 3.590 GB | Vision-language | Cached, not a translation model |
| `moondream/starmie-v1` | 0.003 GB | Vision-language helper | Cached, not a translation model |
| `kyutai/pocket-tts-without-voice-cloning` | 0.210 GB | TTS | Cached, not part of this translation benchmark |

Total HF cache size observed: **5.254 GB**. Argos Translate packages: **not installed / no packages found**. No IndicTrans2 files or downloads were requested.

### Ollama

- Installed: **Ollama 0.40.21** at `C:\Users\susib\AppData\Local\Programs\Ollama\ollama.exe`.
- The user's existing loopback server on `127.0.0.1:11434` reports **`cloud.disabled: false`**; the benchmark correctly refuses that server as NOT TESTED (`Ollama server reports cloud features enabled`). It was left untouched.
- Available local models: **`qwen3.5:4b`** (Q4_K_M, 4.2B, ~3.32 GB) and **`qwen3.5:9b-q4_K_M`** (Q4_K_M, 9.0B, ~6.55 GB).
- For evaluation only, an isolated loopback server was started on `127.0.0.1:11435` with `OLLAMA_NO_CLOUD=1` and the same local model store; `/api/status` reported `cloud.disabled: true`. It was stopped after testing. No download or model installation occurred.
- No configured `STORY_DUBBER_LLM_*` environment variables and no authorized online LLM/Gemini credentials were present. Online providers: **NOT TESTED**.

## 3. Benchmark method and provider results

Command shape (fresh process per provider): `backend\.venv\Scripts\python.exe -B backend/benchmark_narration.py --provider <provider>`. The script sets `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`, installs an audit hook blocking non-loopback `socket.connect` / `socket.getaddrinfo`, isolates one provider per run, and evaluates the same 24 cases. External sampling every 0.5 s recorded process-tree RSS and `nvidia-smi` VRAM/utilisation; those samples are approximate.

| Provider | Model | Status | Accepted | Cold start / first case | Median later case | Peak RSS / server RAM | Peak GPU delta |
|---|---|---|---:|---:|---:|---:|---:|
| OPUS-MT | `Helsinki-NLP/opus-mt-en-dra` | RUN | **22/24** | **11.757 s** | **0.424 s** | **1566.2 MiB** (external tree 1570.3 MiB) | **414 MiB** |
| IndicTrans2 | `ai4bharat/indictrans2-en-indic-dist-200M` | **NOT TESTED** | 0 | - | - | - | - |
| Ollama | `qwen3.5:4b` | **RUN; timed out** | **0/24** (first case timeout; 23 not attempted) | **10.079 s timeout** (direct cold probe: **107.24 s**) | - | server ~**2272.6 MiB** | **1628 MiB** |
| Ollama | `qwen3.5:9b-q4_K_M` | **RUN; timed out** | **0/24** (first case timeout; 23 not attempted) | **10.059 s timeout** | - | server ~**4609.9 MiB** | **1338 MiB** |

- Benchmark wall time for OPUS: **24.26 s** for 24 cases; Python process baseline RSS **60.3 MiB**, max sampled **1566.2 MiB**. Device reported: **cuda**.
- OPUS failures: case 7 (`The bus arrived at 7:30, four minutes late.`) rejected with `Missing or changed number or date; Unexpected number or date`; case 23 (`அந்த blue switch-ஐ மட்டும் அழுத்து!`) rejected with `Empty narration or no Tamil words; Unexpected number or date`. Raw direct probe for case 7 was `பஸ் 7: 30, நான்கு நிமிடம் தாமதமாக வந்தது.` (spacing in `7: 30` triggers the numeric heuristic). Raw probe for case 23 was `DCOP: நீல 99 ST ASL!` (lost protected term/restriction).
- Reference check: all **24/24** draft references passed the automated heuristics with no warnings. This only checks formatting/detectable issues, not human ground truth.
- Ollama 4b cold diagnostic (separate direct loopback probe, not the benchmark): total **107.24 s**, load **57.23 s**, prompt eval **29.80 s**, eval **20.09 s**, thinking length 267 chars; warm second tiny prompt took **53.47 s** (eval **52.81 s**) and occupied only **1.88 GB VRAM**, indicating partial CPU execution on this 4 GB card. Benchmark timeout is 10.0 s and the per-request timeout was not changed.
- Ollama 9b cold-load exceeded the same timeout; benchmark aborted after the first case. Its server RSS reached ~4.61 GB during the aborted load.

## 4. Bilingual quality evaluation

### Scoring key

AI-assisted ratings use a 1-5 scale: 1 = wrong/unusable, 2 = major meaning or grammar defects, 3 = partly useful draft needing edits, 4 = mostly accurate/natural with minor edits, 5 = accurate and natural. Scores are **AI-assisted and unverified**. Human score columns are blank because no human-verified ratings were collected. Automated warnings are from `narration_issues` / benchmark validation and are not semantic ground truth.

### Per-example OPUS-MT outputs (24 examples)

| # | Mode | Original English | Expected Tanglish reference (draft) | Actual OPUS-MT output | Automated warning reasons | Review focus | AI S / N / G / I / T | AI-assisted note |
|---:|---|---|---|---|---|---|---|---|
| 1 | book | The rain stopped before dawn. | விடியறதுக்கு முன்னாடியே மழை நின்னுடுச்சு. | விடியற்காலையில் மழை நின்றது. | None | Timing | 3 / 2 / 4 / 3 / 4 | Formal Tamil; 'before dawn' becomes 'at dawn'; conversational edit needed. |
| 2 | book | A seed needs water before it can sprout. | விதை முளைக்கறதுக்கு முன்னாடி தண்ணீர் வேணும். | ஒரு விதை வளருவதற்கு முன்பு தண்ணீர் தேவை. | None | Prerequisite | 4 / 2 / 4 / 4 / 4 | 'Sprout' generalized to 'grow'; formal register. |
| 3 | book | Friction slows the moving box. | உராய்வால நகரும் பெட்டியோட வேகம் குறையும். | பிளாஸ்டிக் நகர்த்தும் பெட்டியை மெதுவாகிறது. | None | Cause and effect | 1 / 1 / 2 / 1 / 3 | 'Friction' rendered as 'plastic'; meaning broken despite zero automated flags. |
| 4 | book | Gravity pulls objects toward the ground. | Gravity பொருட்களைத் தரையை நோக்கி இழுக்கும். | Gravity நிலத்தை நோக்கி பொருட்களை இழுக்கிறது. | None | Direction | 5 / 3 / 4 / 5 / 4 | Meaning preserved; keeps Gravity; formal word order. |
| 5 | book | The sensor recorded 3.5 volts. | Sensor 3.5 volts பதிவு பண்ணுச்சு. | அது Sensor பதிவு செய்யப்பட்டுள்ளது 3.5 volts. | None | Decimal and unit | 3 / 2 / 2 / 3 / 3 | Awkward passive/word order; numbers and unit intact. |
| 6 | book | The bridge reopened on 2025-08-14. | 2025-08-14 அன்று பாலத்தை மறுபடியும் திறந்தாங்க. | பாலம் மீண்டும் 2025-08-14 திறக்கப்பட்டது. | None | Exact date | 5 / 2 / 4 / 5 / 4 | Accurate date; formal register; usable draft. |
| 7 | book | The bus arrived at 7:30, four minutes late. | Bus 7:30க்கு வந்துச்சு. நாலு நிமிஷம் தாமதம். | [rejected: no accepted output] | Missing or changed number or date; Unexpected number or date | Time and delay | N/A (rejected) | Rejected by number/date heuristic: raw output was 'பஸ் 7: 30, நான்கு நிமிடம் தாமதமாக வந்தது.' (space in 7: 30); raw meaning is close. |
| 8 | book | A shadow gets longer when the light is low. | வெளிச்சம் தாழ்வா இருந்தா நிழல் நீளமா விழும். | ஒளி குறைகையில் நிழல் அதிக நேரம் இருக்கும். | None | Light angle | 2 / 2 / 3 / 2 / 4 | 'Gets longer' mistranslated as 'stays longer'; unflagged semantic error. |
| 9 | book | The battery does not create energy. | Battery சக்தியை உருவாக்காது. | அது Battery சக்தியை படைக்காது. | None | Negation | 3 / 2 / 3 / 3 / 4 | Negation and Battery preserved; awkward 'அது Battery சக்தியை' order. |
| 10 | book | The jar held 12 red beads and 4 blue beads. | ஜாடிக்குள்ள 12 சிவப்பு மணியும் 4 நீல மணியும் இருந்துச்சு. | அந்தக் குகை 12 சிகப்பு மயிர்களையும் 4 நீலநிற மணிகளையும் வைத்திருந்தது. | None | Counts and colors | 2 / 2 / 3 / 2 / 4 | 'Jar' -> 'cave'; red 'beads' -> 'hairs'; major errors unflagged. |
| 11 | book | The baker sent Nila Rao to the old mill. | பழைய மாவு ஆலைக்கு Nila Raoவை அனுப்பினார் அந்த baker. | பேக்கர் அனுப்பப்பட்டார் Nila Rao பழைய கல் வரை. | None | Person and destination | 2 / 2 / 2 / 2 / 3 | Roles corrupted and 'mill' -> 'old stone'; unflagged semantic error. |
| 12 | book | She hid it under the stair. | அதைப் படிக்கட்டுக்குக் கீழே ஒளிச்சு வச்சா. | அவள் stirs கீழே அதை மறைத்து. | None | Continuity: it refers to the silver key | 2 / 1 / 2 / 2 / 2 | 'Stair' left as English 'stirs'; fragment; meaning partly lost. |
| 13 | book | உங்க password யார்கிட்டயும் சொல்லாதீங்க. | உங்க password யார்கிட்டயும் சொல்லாதீங்க. | எஸ்ஹெச்ஏ password ஆம். | None | Mixed source and negation | 1 / 1 / 1 / 1 / 2 | Tamil-dominant mixed source becomes nonsense; validator passed in provider-only path. |
| 14 | manhwa | Duck! The glass is falling! | குனிஞ்சுக்கோ! கண்ணாடி கீழே விழுது! | டிக்!<br>கண்ணாடி விழுகிறது! | None | Urgency and order | 2 / 2 / 3 / 2 / 4 | 'Duck!' -> 'டிக்!' (Tick); urgency and imperative lost. |
| 15 | manhwa | I won't leave you here! | உன்னை இங்கே விட்டுட்டுப் போக மாட்டேன்! | நான் இங்கே நீங்க விட்டு செல்ல மாட்டேன்! | None | Promise and negation | 4 / 2 / 2 / 4 / 3 | Meaning mostly preserved; pronoun/register mismatch (நீங்க) and awkward order. |
| 16 | manhwa | Maya grabbed the rail before the lift fell. | Lift கீழே விழறதுக்கு முன்னாடி Maya கைப்பிடியைப் பிடிச்சா. | Maya எறிதல் விழுமுன் ரயிலை பிடித்து. | None | Sequence | 2 / 2 / 2 / 2 / 3 | 'Lift' -> 'throwing'; 'rail' -> 'train'; action and object wrong. |
| 17 | manhwa | Why did you give Arjun my map? | என்னோட map-ஐ ஏன் Arjunகிட்ட கொடுத்த? | நீ ஏன் கொடுத்தாய் Arjun என் map? | None | Question and ownership | 5 / 3 / 3 / 5 / 4 | Accurate question and ownership; keeps Arjun/map; mostly formal. |
| 18 | manhwa | The shield cracked but did not break. | கேடயத்துல விரிசல் விட்டுச்சு. ஆனா அது உடையல. | கவண் வெடித்தது.<br>ஆனா முறியவில்லை. | None | Crack versus break | 2 / 2 / 3 / 2 / 4 | 'Shield/cracked' -> 'catapult/exploded'; negation preserved. |
| 19 | manhwa | Only 2 potions remain in the bag. | பையில 2 potion மட்டும்தான் மிச்சம். | 2 மட்டும் potion பையில் இருக்க. | None | Count and only | 4 / 3 / 2 / 4 / 3 | Core count/meaning preserved; terse colloquial grammar missing ending. |
| 20 | manhwa | Use the Echo Step skill behind the guard. | காவலாளிக்குப் பின்னாடி Echo Step skill-ஐ use பண்ணு. | பயன்படுத்துக Echo Step skill காவலர் பின்னால். | None | Skill and position | 4 / 2 / 3 / 4 / 4 | Instruction and terms accurate; formal verb and terse position phrase. |
| 21 | manhwa | I missed you, little brother. | தம்பி, உன்னை ரொம்ப miss பண்ணேன். | நான் சிறிய சகோதரன்.<br>நீங்க தவறியது. | None | Affection | 1 / 1 / 2 / 1 / 3 | Meaning reversed/corrupted; affection lost. |
| 22 | manhwa | The system won't open the dungeon yet. | System இப்போதைக்கு dungeon-ஐத் திறக்காது. | அது system திறக்க முடியாது dungeon இன்னும். | None | Negation and timing | 3 / 2 / 2 / 3 / 3 | Terms, negation and timing mostly present; awkward grammar. |
| 23 | manhwa | அந்த blue switch-ஐ மட்டும் அழுத்து! | அந்த blue switch-ஐ மட்டும் அழுத்து! | [rejected: no accepted output] | Empty narration or no Tamil words; Unexpected number or date | Mixed source and restriction | N/A (rejected) | Rejected; raw output 'DCOP: நீல 99 ST ASL!' loses protected 'blue switch', restriction and injects 99. |
| 24 | manhwa | He slid left as the blade scraped the wall. | கத்தி சுவரை உரசும்போது அவன் இடது பக்கம் சரிஞ்சு நகர்ந்தான். | சுவரில் பிளவு துண்டிக்கப்பட்டபோது அவர் விட்டுச் சென்றார். | None | Direction and simultaneous action | 1 / 2 / 2 / 1 / 4 | Action and direction entirely wrong ('crack/cut/left'); unflagged. |

**AI-assisted column key:** S = semantic accuracy, N = natural Tamil-English speech, G = grammar, I = speaker intent, T = TTS-text suitability. TTS suitability is based on text readability for speech synthesis only; no audio was generated for these 24 cases.

- AI-assisted average across 22 accepted OPUS outputs: S **2.77**, N **1.95**, G **2.64**, I **2.77**, T **3.45**.
- **11 of 22** accepted outputs received AI semantic-accuracy score <= 2 (#3, #8, #10, #11, #12, #13, #14, #16, #18, #21, #24) despite passing automated checks. This demonstrates a major automated-metric blind spot: Tamil-script presence, numbers and protected-term checks did not catch wrong meaning.
- IndicTrans2 and both Ollama models produced **no actual accepted outputs**, so their quality scores are N/A; no scores were fabricated.
- Glossary preservation: 8 accepted OPUS cases with non-empty glossaries preserved protected/glossary terms under validation; case 23 (also glossary-bearing) was rejected. The provider-only path bypassed an early Tamil-dominant source safeguard for case 13 and accepted nonsense.

### Provider outputs / status by example

| # | IndicTrans2 | Ollama `qwen3.5:4b` | Ollama `qwen3.5:9b-q4_K_M` |
|---:|---|---|---|
| 1 | NOT TESTED (model not cached) | TIMEOUT 10.079 s | TIMEOUT 10.059 s |
| 2 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 3 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 4 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 5 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 6 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 7 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 8 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 9 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 10 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 11 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 12 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 13 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 14 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 15 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 16 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 17 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 18 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 19 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 20 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 21 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 22 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 23 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |
| 24 | NOT TESTED (model not cached) | Not attempted (stopped after timeout) | Not attempted (stopped after timeout) |

## 5. Performance, network isolation and glossary summary

- **OPUS-MT:** cold-start/first-case **11.757 s**; warm median later-case **0.424 s**; wall **24.26 s**; accepted **22/24**, rejected **2/24**; Python max RSS **1566.2 MiB**; sampled GPU delta **414 MiB**; peak GPU utilisation **37%**. No crash occurred.
- **IndicTrans2:** no model files cached; provider could not be loaded; **NOT TESTED**, 0 results, no network use.
- **Ollama:** both installed models failed the benchmark's first case at the 10 s request timeout; 4b's direct cold probe took **107.24 s** and warm tiny prompt **53.47 s**; 9b exceeded timeout on cold load. Both are unusable under the current 10 s request timeout and 4 GB VRAM configuration without an approved model/prompt/runtime change.
- **Offline/network isolation:** provider benchmark processes ran with `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and the benchmark audit hook rejecting non-loopback connections/DNS. OPUS loaded from cache and completed under this guard. Ollama evaluation used only loopback `127.0.0.1` with an isolated server whose `/api/status` confirmed cloud disabled; no external network call was observed. This is process-level offline enforcement, not a physical network disconnection test.
- **Glossary:** OPUS protected terms were preserved on accepted runs by validation; mixed-source case 23 failed and case 13 passed with nonsense, so glossary/automated acceptance is not a sufficient semantic quality gate.

## 6. Recommended configurations

1. **Lightweight offline (current default candidate): OPUS-MT only** — cached `Helsinki-NLP/opus-mt-en-dra`; fits current hardware (0.58 GB disk, ~0.4 GB VRAM delta, ~1.57 GB RSS), warm median 0.42 s, 22/24 accepted. Keep it as fallback/default until comparative quality justifies a change. It is a draft generator, not publication-quality Tamil; expect manual semantic/idiom edits.
2. **Balanced offline:** OPUS-MT + project glossary + mandatory review workflow; do not claim high quality from automated checks alone. If IndicTrans2 is approved for download later, evaluate it as a balanced candidate, but it is untested here and no download was performed.
3. **High-quality offline:** **not currently available on this hardware/configuration**. Ollama qwen3.5:4b and 9b are not viable with the existing 10 s timeout and 4 GB VRAM (cold 107 s / timeouts; partial CPU offload even at 4b). Only consider after explicit approval for a smaller local model or runtime/prompt changes (e.g. disabling model thinking) and a fresh quality benchmark; no change was made.
4. **Online with low token consumption (conditional, not tested):** no online provider is configured/authorized in this environment. If authorized, use page-level prompts with the existing bounded `PREV_TAIL_READ_ONLY` window, glossary masking, and strict output validation; keep OPUS-MT as offline fallback. Do not switch the default provider based on unmeasured online output.

## 7. Limitations

- IndicTrans2 is absent from the local cache; Ollama models timeout on this machine configuration; no online provider was configured or authorized; therefore no quality comparison including those providers was possible.
- AI-assisted review is not a verified human bilingual evaluation; all human score fields are empty. Semantic ratings are provisional.
- Benchmark references are draft calibration references, not gold-standard translations; reference heuristics may accept imperfect Tamil.
- RSS/VRAM figures are sampled externally at ~0.5 s intervals and include background noise; Ollama server RAM is outside the benchmark process measurement.
- Offline isolation is process-level (offline env plus audit hook); not a physical network-disconnection test. No TTS/audio judgment was performed in Task 04.

## 8. Files and next action

- Markdown report: `D:\AI ass\tamil-story-dubber\NARRATION_BENCHMARK_REPORT.md`
- CSV: `D:\AI ass\tamil-story-dubber\narration_benchmark_results.csv` (long format: one row per case/provider; blank human score columns; provider status preserved).
- **Next action:** keep OPUS-MT as the available offline fallback and default; require human review for its outputs. Obtain approval for a controlled IndicTrans2/smaller Ollama evaluation (or an authorized low-token online provider) before changing defaults; first address Ollama cold-start/timeout feasibility and evaluate whether model thinking can be disabled without weakening limits.
