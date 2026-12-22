# Offline Translation Quality

## Test evidence

- Provider: `Helsinki-NLP/opus-mt-en-dra` through public `translate_items(engine="opus_mt_dra")`.
- Model loading used `local_files_only=True`; process ran with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
- Online-provider guard: `_build_translators` was replaced with an assertion that would fail if called; translation completed.
- Results: 25/25 outputs contained Tamil Unicode; empty outputs: 0; distinct outputs: 25/25.
- This is cache-only model verification. No physical network disconnection was performed; see `OFFLINE_NETWORK_TEST.md`.
- Runtime dependencies: torch 2.14.1+cu126, Transformers 4.57.6, sentencepiece 0.2.3; CUDA 12.6 available.

| English source | Actual Tamil output |
|---|---|
| Hello, how are you? | ஹலோ, எப்படி இருக்கிறீர்கள்? |
| Where are you going? | எங்கே போகிறீர்கள்? |
| What are you doing here?! | நீ இங்கே என்ன செய்கிறாய்? |
| I will never forgive you! | நான் மன்னிக்க மாட்டேன்! |
| Please, wait for me. | தயவு செய்து, என்னை காத்திருக்க. |
| Run away! | ஓடி! |
| Are you hurt? | நீங்கள் காயம்? |
| I am so happy to see you. | நான் உன்னை பார்க்க மிகவும் மகிழ்ச்சியாக இருக்கிறேன். |
| This is not the end. | இந்த முடிவு இல்லை. |
| You must be joking. | நீங்கள் கேலி செய்ய வேண்டும். |
| I cannot believe this happened. | நான் இந்த நடந்தது நம்ப முடியவில்லை. |
| The old man told a tale of magic. | பழைய மனிதன் மாயவித்தை ஒரு கதை கூறினார். |
| Princess Mira, follow me. | மிரா இளவரசன், என்னை பின்பற்ற. |
| Captain Rivan has returned. | கேப்டன் ரிவான் திரும்பினார். |
| My lord, the enemy is approaching! | என் எஜமானர், எதிரி வந்து கொண்டிருக்கிறார்! |
| Why did you leave me alone? | ஏன் என்னை தனியாக விட்டு? |
| I will protect everyone, no matter what. | நான் எப்படியும், அனைத்து பாதுகாக்க வேண்டும். |
| The door is locked from the inside. | கதவு உள்ளே இருந்து பூட்டப்பட்டுள்ளது. |
| He looked at her with tears in his eyes. | அவன் அவளைக் கண்களில் கண்ணீரோடு பார்த்தான். |
| Do not move, or I will strike! | நகர்த்தாதீர்கள், அல்லது நான் தாக்குவேன்! |
| That was a close call. | அது ஒரு நெருங்கிய அழைப்பு. |
| What a ridiculous situation! | என்னே ஒரு பரிதாபகரமான நிலைமை! |
| Siyoon, you are our only hope. | சீயோன், நீ எங்கள் ஒரே நம்பிக்கை. |
| I am sorry... I should have trusted you. | நான் வருந்துகிறேன் ... நான் உன்னை நம்பியிருக்க வேண்டும். |
| The monster roared as the tower collapsed. | அந்த கோபுரம் இடிந்து விழுந்தது. |

## Quality review

- Conversational Tamil: understandable but usually formal/polite, not consistently colloquial.
- Questions and exclamations: punctuation and question intent mostly preserved in this sample.
- Emotional lines: anger, apology, and fear are broadly conveyed; register and idioms need editing.
- Names: transliterated, but canonical spelling should be supplied in the project glossary.
- “Run away!” became `ஓடி!`, an incomplete command. Suggested correction: `தப்பி ஓடு!`.
- “The monster roared as the tower collapsed.” became `அந்த கோபுரம் இடிந்து விழுந்தது.` and omitted the monster and roar. Suggested correction: `கோபுரம் இடிந்து விழுந்தபோது அந்த அரக்கன் கர்ஜித்தான்.`
- “That was a close call.” was rendered too literally; suggested natural line: `மயிரிழையில் தப்பித்தோம்.`
- Long multi-sentence dialogue: NOT TESTED. The sample uses individual short and medium lines.
- Glossary: placeholder preservation exists; existing deterministic glossary regression is online/mock-route coverage. Cached opus glossary preservation was not isolated, so PARTIALLY VERIFIED.
- Duplicate output: none among these 25. Untranslated/empty output: none. Tamil-script presence does not catch semantic omissions.

## Corrections and use

Review every line before TTS, add canonical names and lore terms to the project glossary, and correct idioms or omitted meaning manually. Treat model output as a draft.
