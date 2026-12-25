"""Existing-provider comparison on original short dialogue examples."""
import sys
import time

import translator
from benchmark_narration import _block_external_network

examples = [
    "Why'd you make me your adjutant?!",
    "Wow, I'd really get killed if I get caught.",
]
for source in examples:
    started = time.perf_counter()
    review = []
    try:
        value = translator.translate_page_script(source, mode="manhwa", engine="online",
                                                 cache={}, glossary={}, review=review)
        print("ONLINE", repr(source), repr(value), review, round(time.perf_counter() - started, 3))
    except RuntimeError as exc:
        print("ONLINE_FAILED", repr(source), str(exc), review, round(time.perf_counter() - started, 3))

sys.addaudithook(_block_external_network)
for source in examples:
    started = time.perf_counter()
    review = []
    try:
        value = translator.translate_page_script(source, mode="manhwa", engine="offline",
                                                 provider_only=translator.OPUS_MT_DRA_MODEL_NAME,
                                                 cache={}, glossary={}, review=review)
        print("OFFLINE_OPUS", repr(source), repr(value), review, round(time.perf_counter() - started, 3))
    except RuntimeError as exc:
        print("OFFLINE_FAILED", repr(source), str(exc), review, round(time.perf_counter() - started, 3))
