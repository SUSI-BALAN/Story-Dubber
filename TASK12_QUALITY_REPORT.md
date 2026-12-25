# Task 12 narration quality and review evidence

Date: 2026-12-24. Decision: **PARTIAL PASS**. Rendering works, but automatic semantic fidelity and natural Tanglish are not proven. No models or packages were downloaded.

The named `kadhai-studio_1.mp4` was not present in the inspected workspace, so its original subtitle text could not be extracted for a direct before/after comparison. The comparisons below use the user's two source examples and the prior recorded benchmark as the baseline.

## Changes

- The existing EasyOCR pipeline already sorts boxes and groups nearby lines into one bubble. It now preserves a `source_kind` hint (dialogue, parenthesized thought, or recognized sound effect) and flags edge-touching or trailing-fragment text for panel review. Shape-based narration-box classification is unavailable from text boxes alone; unknown cases remain for human review. No missing words are invented.
- Translation style is selectable and saved with the project. Natural Tanglish is the default Manhwa style; provider order is unchanged. The optional configured LLM receives the selected style and bounded story context. Cached MT providers remain drafts, with only conservative existing text polish. Changing style creates a separate translation cache identity.
- Successful drafts involving military titles or capture terms, missing question punctuation, or flagged OCR are marked **Needs review**. The original and narration remain side by side, approved text remains protected, selected dialogue can be retried, and the existing stable-line-ID script paste remains available. Final export is blocked for unresolved unapproved lines; draft export remains available.

## Actual provider results

`backend/.venv/Scripts/python.exe -B task12_quality_probe.py` used two original examples. Online results depend on live free-provider availability. Offline OPUS ran under the benchmark audit hook blocking external DNS/socket access with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.

| Source | Online output, time | Offline OPUS output, time | Assessment |
| --- | --- | --- | --- |
| `Why'd you make me your adjutant?!` | `நீ ஏன் என்னை உன் உதவியாளராக்கினாய்?!` (3.133 s) | `Why'd நீங்க என்னை உங்க ஆஜஸ்ட் செய்ய?` (9.748 s cold) | Online preserves assistant role but is formal and changes register; OPUS is inaccurate. Both require bilingual review. |
| `Wow, I'd really get killed if I get caught.` | `ஆஹா. நான் மாட்டிக்கொண்டால் நிச்சயம் கொல்லப்படுவேன்.` (3.299 s) | `ஓ. நான் பிடிபட்டால் நான் உண்மையில் கொல்லப்படும்.` (0.314 s warm) | Neither substitutes kidnapping; both are formal/awkward and lose emotional tone. Review required. |

These are actual outputs, not the user's suggested target phrasing. The selected style cannot force a generic MT provider to produce natural colloquial Tamil. A configured local LLM may use the style prompt, but live LLM quality was not verified.

The existing 24-case benchmark was rerun with cached OPUS and blocked external network: **22/24 accepted**, cold first case **11.975 s**, later-case median **0.512 s**. The previous report recorded 22/24, 11.757 s, and 0.424 s. The acceptance count did not improve. Earlier AI-assisted review found 11 of 22 accepted outputs with semantic score at most 2/5; no new human bilingual scoring was done. Glossary masking and validation still need manual meaning checks.

## Verification and limits

`test_task12_quality` and `test_task06_cache_and_low_memory` passed (13 tests). The cache tests verify that changed text changes only the affected TTS/segment identities. A fresh two-panel edit probe rendered its first pass, but the second real MMS synthesis was rejected by the existing 4 GiB RAM reserve (4.2 GiB required); real selective regeneration therefore remains **NOT VERIFIED** in this run. The resource limit was preserved. Full regression and build results are recorded in the task response.

Release remains blocked pending human bilingual review of names, relationships, negation, questions, intent, military/fantasy terminology, and every clipped OCR bubble. The rule-based checks flag specific risks; they cannot repair or detect arbitrary semantic errors.
