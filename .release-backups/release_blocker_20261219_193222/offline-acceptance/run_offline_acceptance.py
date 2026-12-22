"""Call the restarted local Story-Dubber API; never contacts a public host."""
from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "http://127.0.0.1:8000/api/translate"
WORKSPACE = str(HERE / "workspace")
TA = re.compile(r"[\u0B80-\u0BFF]")

FULL = [
    "Did you really cross the northern pass alone?",
    "I promised your sister I would bring you home.",
    "Why is the lantern burning when nobody is inside?",
    "Don't you dare touch that seal!",
    "Even after all these years, I still remember your laugh.",
    "Master Arin, the eastern gate has fallen.",
    "The prince grabbed her hand before she could leave.",
    "We have only one chance, so listen carefully.",
    "I thought I had lost you forever.",
    "That monster is afraid of the sunlight.",
    "No matter how many times you fail, stand up again.",
    "What the heck is that thing?",
    "You have some nerve showing your face here.",
    "I can't believe you kept this secret from me.",
    "Quick, get behind the wall!",
    "The healer whispered a prayer over the wounded child.",
    "If you betray us, I will find you.",
    "Her voice trembled, but she refused to look away.",
    "The academy bell rang three times before dawn.",
    "Let's go home together, shall we?",
    "I would rather die than become your puppet.",
    "The crown belongs to the rightful heir.",
    "Stop pretending that you don't care!",
    "He laughed bitterly as the rain soaked his cloak.",
    "The dragon's shadow covered the entire village.",
]

SMALL = [
    "The moon has risen above the silent harbor.",
    "Did you hear someone calling our names?",
    "I will wait here until you return.",
    "Run, the bridge is about to collapse!",
    "She smiled through her tears and nodded.",
]


def save_error(label: str, error: str, status: int | None = None) -> Path:
    """Persist failures too, so a failed run has reviewable evidence."""
    report = {
        "tested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "label": label,
        "endpoint": API,
        "http_status": status,
        "error": error,
    }
    output = HERE / f"{label}_results.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    print(f"Failure evidence: {output}")
    return output


def translate(sentences: list[str], label: str) -> int:
    Path(WORKSPACE).mkdir(parents=True, exist_ok=True)
    payload = {
        "engine": "opus_mt_dra",
        "workspace_dir": WORKSPACE,
        "blocks": [
            {"id": f"{label}-{i:02d}", "original_text": text}
            for i, text in enumerate(sentences, 1)
        ],
    }
    request = urllib.request.Request(
        API,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            result = json.loads(response.read().decode("utf-8"))
            status = response.status
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        save_error(label, detail, exc.code)
        return 1
    except Exception as exc:  # noqa: BLE001
        save_error(label, f"{type(exc).__name__}: {exc}")
        return 1

    blocks = result.get("blocks") or []
    rows = [
        {
            "source": source,
            "tamil": str(block.get("tamil_text") or ""),
            "translated": bool(block.get("translated")),
            "has_tamil_unicode": bool(TA.search(str(block.get("tamil_text") or ""))),
            "same_as_source": str(block.get("tamil_text") or "").strip() == source.strip(),
        }
        for source, block in zip(sentences, blocks)
    ]
    duplicate_count = len(rows) - len({row["tamil"] for row in rows})
    report = {
        "tested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "label": label,
        "endpoint": API,
        "http_status": status,
        "requested": len(sentences),
        "returned": len(rows),
        "tamil_unicode_count": sum(row["has_tamil_unicode"] for row in rows),
        "empty_count": sum(not row["tamil"].strip() for row in rows),
        "translated_false_count": sum(not row["translated"] for row in rows),
        "same_as_source_count": sum(row["same_as_source"] for row in rows),
        "duplicate_output_count": duplicate_count,
        "rows": rows,
    }
    output = HERE / f"{label}_results.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=False))
    print(f"Full actual translations: {output}")
    valid = (
        status == 200
        and len(rows) == len(sentences)
        and report["empty_count"] == 0
        and report["translated_false_count"] == 0
        and report["tamil_unicode_count"] == len(sentences)
    )
    return 0 if valid else 1


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"
    if mode == "full":
        raise SystemExit(translate(FULL, "offline_25"))
    if mode == "smoke":
        raise SystemExit(translate(SMALL, "offline_restart_5"))
    raise SystemExit("Usage: run_offline_acceptance.py [full|smoke]")
