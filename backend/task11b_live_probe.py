"""Small, explicit provider probe for original all-caps Manhwa dialogue."""
import translator

source = "NILA FOUND THE MAP. THE GATE IS OPEN!"
print("SOURCE", source)
for provider in ("google", "mymemory", translator.OPUS_MT_DRA_MODEL_NAME, None):
    review = []
    try:
        result = translator.translate_page_script(
            source, mode="manhwa", engine="online", provider_only=provider,
            cache={}, glossary={}, review=review,
        )
        print("PROVIDER", provider or "full fallback", "RESULT", repr(result), "REVIEW", review)
    except RuntimeError as exc:
        print("PROVIDER", provider or "full fallback", "ERROR", str(exc), "REVIEW", review)
