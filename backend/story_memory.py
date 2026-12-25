"""Project notes and bounded, deterministic context selection."""

import re
from itertools import islice

VERSION = 1
DEFAULT_BUDGET = 800
MAX_BUDGET = 2000


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def normalize_memory(value):
    value = value if isinstance(value, dict) else {}
    budget = value.get("context_budget")
    if type(budget) is not int:
        budget = DEFAULT_BUDGET
    glossary = value.get("glossary")
    glossary = glossary if isinstance(glossary, dict) else {}
    ids = value.get("character_ids")
    ids = ids if isinstance(ids, list) else []
    return {
        "version": VERSION,
        "context_budget": max(0, min(budget, MAX_BUDGET)),
        "chapter_summary": _text(value.get("chapter_summary"), 1500),
        "scene": _text(value.get("scene"), 160),
        "scene_summary": _text(value.get("scene_summary"), 600),
        "relationships": _text(value.get("relationships"), 3000),
        "events": _text(value.get("events"), 3000),
        "character_ids": list(dict.fromkeys(_text(item, 120) for item in ids[:128] if _text(item, 120))),
        "glossary": {term: target for raw_term, raw_target in islice(glossary.items(), 128)
                     if (term := _text(raw_term, 100)) and (target := _text(raw_target, 100))},
    }


def confirmed_character(block):
    value = block.get("character_id")
    return (_text(value, 120) or None) if block.get("speaker_confirmed") is not False else None


def book_page_number(block):
    raw = block.get("page_number")
    if raw not in (None, ""):
        try:
            return int(raw)
        except (TypeError, ValueError, OverflowError):
            pass
    match = re.fullmatch(r"[Pp]([0-9]+)", str(block.get("line_id") or "").strip())
    return int(match.group(1)) if match else None


def select_context(memory, profiles, block, source, previous_tail, approved_prior=""):
    """Select facts by explicit speaker ID or whole-name mentions."""
    budget = memory["context_budget"]
    tail = previous_tail[-min(400, budget):] if budget else ""
    available = budget - len(tail)
    speaker = confirmed_character(block)
    glossary = {}
    matches = []
    alias_targets = {}
    for profile in profiles:
        name = profile["name"]
        aliases = (name, *profile.get("aliases", ()))
        pronunciation = profile.get("pronunciation") or name
        for alias in aliases:
            alias_targets.setdefault(alias.casefold(), set()).add(pronunciation)
        mentioned = any(_mentions(source, alias) for alias in aliases)
        if mentioned or profile["id"] == speaker:
            matches.append((profile, aliases))
    lines = []
    relevant = set()
    for profile, aliases in matches:
        if profile["id"] == speaker:
            spoken = profile.get("pronunciation")
            label = f"{profile['name']} (spoken: {spoken})" if spoken else profile["name"]
            lines.append(f"Confirmed speaker: {label}")
        else:
            lines.append(f"Mentioned character: {profile['name']}")
        for alias in aliases:
            relevant.add(alias)
            targets = alias_targets[alias.casefold()]
            if _mentions(source, alias) and (len(targets) == 1 or profile["id"] == speaker):
                glossary.setdefault(alias, profile.get("pronunciation") or profile["name"])
                if profile["id"] == speaker:
                    glossary[alias] = profile.get("pronunciation") or profile["name"]

    if memory["scene_summary"]:
        scene = f"{memory['scene']}: " if memory["scene"] else ""
        lines.append(f"Approved scene: {scene}{memory['scene_summary']}")
    elif memory["scene"]:
        lines.append(f"Current scene: {memory['scene']}")
    elif memory["chapter_summary"]:
        lines.append(f"Approved chapter summary: {memory['chapter_summary']}")
    if approved_prior:
        lines.append(f"Previous approved narration: {approved_prior[-140:]}")
    glossary.update(memory["glossary"])
    relevant.update(term for term in glossary if _mentions(source, term))
    for field, label in (("relationships", "Confirmed relationship"), ("events", "Approved event")):
        for fact in memory[field].splitlines():
            if any(_mentions(fact, term) for term in relevant):
                lines.append(f"{label}: {fact.strip()}")
    selected = []
    for line in lines:
        line = " ".join(line.split())
        cost = len(line) + bool(selected)
        if cost <= available:
            selected.append(line)
            available -= cost
    return tail, "\n".join(selected), {term: value for term, value in glossary.items() if _mentions(source, term)}


def _mentions(text, term):
    return bool(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.IGNORECASE))
