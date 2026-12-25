"""Small, download-free Tanglish benchmark. Run one provider per process."""

import argparse
import json
import os
import statistics
import sys
import time
import urllib.request

import psutil

from narration_quality import narration_issues

# Original draft references for reviewer calibration. Alternatives are valid.
# Each note names a detail a bilingual reviewer should check.
CASES = [
    ("book", "The rain stopped before dawn.", "விடியறதுக்கு முன்னாடியே மழை நின்னுடுச்சு.", "Timing", {}),
    ("book", "A seed needs water before it can sprout.", "விதை முளைக்கறதுக்கு முன்னாடி தண்ணீர் வேணும்.", "Prerequisite", {}),
    ("book", "Friction slows the moving box.", "உராய்வால நகரும் பெட்டியோட வேகம் குறையும்.", "Cause and effect", {}),
    ("book", "Gravity pulls objects toward the ground.", "Gravity பொருட்களைத் தரையை நோக்கி இழுக்கும்.", "Direction", {"Gravity": "Gravity"}),
    ("book", "The sensor recorded 3.5 volts.", "Sensor 3.5 volts பதிவு பண்ணுச்சு.", "Decimal and unit", {"sensor": "Sensor", "volts": "volts"}),
    ("book", "The bridge reopened on 2025-08-14.", "2025-08-14 அன்று பாலத்தை மறுபடியும் திறந்தாங்க.", "Exact date", {}),
    ("book", "The bus arrived at 7:30, four minutes late.", "Bus 7:30க்கு வந்துச்சு. நாலு நிமிஷம் தாமதம்.", "Time and delay", {}),
    ("book", "A shadow gets longer when the light is low.", "வெளிச்சம் தாழ்வா இருந்தா நிழல் நீளமா விழும்.", "Light angle", {}),
    ("book", "The battery does not create energy.", "Battery சக்தியை உருவாக்காது.", "Negation", {"battery": "Battery"}),
    ("book", "The jar held 12 red beads and 4 blue beads.", "ஜாடிக்குள்ள 12 சிவப்பு மணியும் 4 நீல மணியும் இருந்துச்சு.", "Counts and colors", {}),
    ("book", "The baker sent Nila Rao to the old mill.", "பழைய மாவு ஆலைக்கு Nila Raoவை அனுப்பினார் அந்த baker.", "Person and destination", {"Nila Rao": "Nila Rao"}),
    ("book", "She hid it under the stair.", "அதைப் படிக்கட்டுக்குக் கீழே ஒளிச்சு வச்சா.", "Continuity: it refers to the silver key", {}),
    ("book", "உங்க password யார்கிட்டயும் சொல்லாதீங்க.", "உங்க password யார்கிட்டயும் சொல்லாதீங்க.", "Mixed source and negation", {"password": "password"}),
    ("manhwa", "Duck! The glass is falling!", "குனிஞ்சுக்கோ! கண்ணாடி கீழே விழுது!", "Urgency and order", {}),
    ("manhwa", "I won't leave you here!", "உன்னை இங்கே விட்டுட்டுப் போக மாட்டேன்!", "Promise and negation", {}),
    ("manhwa", "Maya grabbed the rail before the lift fell.", "Lift கீழே விழறதுக்கு முன்னாடி Maya கைப்பிடியைப் பிடிச்சா.", "Sequence", {"Maya": "Maya"}),
    ("manhwa", "Why did you give Arjun my map?", "என்னோட map-ஐ ஏன் Arjunகிட்ட கொடுத்த?", "Question and ownership", {"Arjun": "Arjun", "map": "map"}),
    ("manhwa", "The shield cracked but did not break.", "கேடயத்துல விரிசல் விட்டுச்சு. ஆனா அது உடையல.", "Crack versus break", {}),
    ("manhwa", "Only 2 potions remain in the bag.", "பையில 2 potion மட்டும்தான் மிச்சம்.", "Count and only", {"potions": "potion"}),
    ("manhwa", "Use the Echo Step skill behind the guard.", "காவலாளிக்குப் பின்னாடி Echo Step skill-ஐ use பண்ணு.", "Skill and position", {"Echo Step": "Echo Step"}),
    ("manhwa", "I missed you, little brother.", "தம்பி, உன்னை ரொம்ப miss பண்ணேன்.", "Affection", {}),
    ("manhwa", "The system won't open the dungeon yet.", "System இப்போதைக்கு dungeon-ஐத் திறக்காது.", "Negation and timing", {}),
    ("manhwa", "அந்த blue switch-ஐ மட்டும் அழுத்து!", "அந்த blue switch-ஐ மட்டும் அழுத்து!", "Mixed source and restriction", {"blue switch": "blue switch"}),
    ("manhwa", "He slid left as the blade scraped the wall.", "கத்தி சுவரை உரசும்போது அவன் இடது பக்கம் சரிஞ்சு நகர்ந்தான்.", "Direction and simultaneous action", {}),
]
CONTINUITY = {"She hid it under the stair.": "She found the silver key beside the lamp."}


def _block_external_network(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Benchmark blocks external connections")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", "::1"):
        raise PermissionError("Benchmark blocks external name resolution")


def run(provider, limit=None):
    cases = CASES[:limit]
    if provider == "references":
        return {"status": "DRAFT REFERENCES", "cases": [
            {"mode": mode, "source": source, "reference": reference, "review": note,
             "heuristics": narration_issues(source, reference, protected_terms=tuple(glossary.values()))}
            for mode, source, reference, note, glossary in cases
        ]}

    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import model_manager
    import translator

    providers = {"opus": translator.OPUS_MT_DRA_MODEL_NAME,
                 "indic": translator.INDICTRANS2_MODEL_NAME, "ollama": "llm"}
    model = providers[provider]
    if provider == "ollama":
        endpoint = translator._offline_ollama_url(os.getenv(
            "STORY_DUBBER_LLM_ENDPOINT", "http://127.0.0.1:11434/api/generate"))
        name = os.getenv("STORY_DUBBER_LLM_MODEL", "").strip()
        if not endpoint:
            return {"status": "NOT TESTED", "reason": "Ollama endpoint is not loopback"}
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), translator._NoRedirect())
        try:
            if not translator._ollama_cloud_disabled(opener.open, endpoint):
                return {"status": "NOT TESTED", "reason": "Ollama server reports cloud features enabled"}
            with opener.open(endpoint.removesuffix("/api/generate") + "/api/tags", timeout=3) as response:
                installed = [item["name"] for item in json.load(response)["models"]]
        except (OSError, ValueError, KeyError) as exc:
            return {"status": "NOT TESTED", "reason": f"Ollama loopback unavailable ({type(exc).__name__})"}
        if not name or name not in installed:
            return {"status": "NOT TESTED", "reason": "Set STORY_DUBBER_LLM_MODEL to an installed model tag",
                    "installed": installed}
        os.environ.update(STORY_DUBBER_LLM_PROVIDER="ollama", STORY_DUBBER_LLM_ENDPOINT=endpoint)
    else:
        from huggingface_hub import try_to_load_from_cache

        if not isinstance(try_to_load_from_cache(model, "config.json"), str):
            return {"status": "NOT TESTED", "reason": "Model config missing from local cache", "model": model}

    process = psutil.Process()
    baseline = process.memory_info().rss
    results = []
    for mode, source, reference, note, glossary in cases:
        review = []
        start = time.perf_counter()
        try:
            narration = translator.translate_page_script(
                source, CONTINUITY.get(source, ""), mode, "offline", glossary=glossary,
                cache={}, review=review, provider_only=model,
            )
        except RuntimeError:
            narration = None
        elapsed = time.perf_counter() - start
        results.append({"mode": mode, "source": source, "reference": reference, "review_note": note,
                        "narration": narration, "flags": review, "seconds": round(elapsed, 3),
                        "rss_mib": round(process.memory_info().rss / 2**20, 1)})
        if provider == "ollama" and narration is None and elapsed >= translator.REQUEST_TIMEOUT:
            break
    return {
        "status": "RUN", "provider": provider, "model": name if provider == "ollama" else model,
        "device": model_manager.active_device() if provider != "ollama" else None,
        "baseline_rss_mib": round(baseline / 2**20, 1),
        "max_sampled_rss_mib": max(case["rss_mib"] for case in results),
        "first_case_seconds": results[0]["seconds"],
        "median_later_case_seconds": statistics.median(case["seconds"] for case in results[1:]) if len(results) > 1 else None,
        "accepted": sum(case["narration"] is not None for case in results), "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("references", "opus", "indic", "ollama"), default="references")
    parser.add_argument("--limit", type=int, choices=range(1, len(CASES) + 1), metavar="1–24")
    args = parser.parse_args()
    if args.provider != "references":
        sys.addaudithook(_block_external_network)
    print(json.dumps(run(args.provider, args.limit), ensure_ascii=True, indent=2))
