"""Conservative checks for Tanglish narration candidates."""

import re
import unicodedata
from collections import Counter

_TAMIL_LETTER = re.compile(r"[\u0B85-\u0BB9]")
_NUMBER = re.compile(r"(?<![\w])\d+(?:[.,:/-]\d+)*(?![\d])")
OCR_ACRONYMS = frozenset("HP MP XP NPC RPG AI UI API CPU GPU NASA NATO UNESCO HTML HTTP HTTPS JSON FFMPEG".split())
_ENGLISH_PROFANITY = re.compile(r"\b(?:motherfuck\w*|fuck\w*|bullshit\w*|assholes?)\b", re.I)
_NAME = re.compile(r"(?<![.!?]) ([A-Z][a-z]{2,}|[A-Z]{2,})(?!\w)")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+|\n+")
_ENGLISH_NEGATION = re.compile(r"\b(?:not|never|cannot|no longer|\w+n['’]t)\b", re.I)
_TAMIL_NEGATION = re.compile(r"இல்ல|மாட்ட|முடியாத|கூடாத|வேண்டாம்|வேணாம்|வில்லை|க்காது|டாது|படாது|உடையல")


def _numbers(text):
    digits = "".join(str(unicodedata.decimal(char, char)) for char in text)
    return Counter(number.replace(",", "") for number in _NUMBER.findall(digits))


def _sentence_keys(text):
    return [
        key for sentence in _SENTENCE.split(text)
        if (key := " ".join(sentence.strip(" .!?…\"“”").casefold().split()))
    ]


def manhwa_ocr_correction(source):
    """Correct a known OCR substitution and surface the uncertainty for review."""
    corrected, count = re.subn(r"\barolnd\b", "around", source, flags=re.I)
    warning = "Possible OCR correction: AROLND → around. Compare with the panel."
    return corrected, [warning] if count else []


def narration_failure(result):
    """Reject output that cannot be presented as usable Tamil narration."""
    if not isinstance(result, str) or not result.strip():
        return "Empty narration"
    if not _TAMIL_LETTER.search(result):
        return "No Tamil words"
    if re.search(r"```|</?\w+[^>]*>|\[\[|\ufffd", result):
        return "Malformed narration"
    return None


def narration_issues(source, result, *, protected_terms=(), mode=None, narration_style=None):
    """Return review reasons. Human judgment is required for story fidelity."""
    failure = narration_failure(result)
    if failure:
        return [failure]

    issues = []
    prose = result
    source_prose = source
    for term in protected_terms:
        if not re.search(r"(?<!\w)" + re.escape(term) + r"(?![A-Za-z])", result, re.I):
            issues.append("Missing protected term")
        prose = prose.replace(term, "")
        source_prose = source_prose.replace(term, "")
    if any(char.isalpha() and not re.match(r"[\u0B80-\u0BFF]", char)
           and "LATIN" not in unicodedata.name(char, "") for char in prose):
        issues.append("Unexpected language fragment")
    if _ENGLISH_PROFANITY.search(prose) and not _ENGLISH_PROFANITY.search(source_prose):
        issues.append("Unexpected English profanity; compare with the source")
    source_numbers = _numbers(source_prose)
    result_numbers = _numbers(prose)
    if source_numbers - result_numbers:
        issues.append("Missing or changed number or date")
    if result_numbers - source_numbers:
        issues.append("Unexpected number or date")
    if _ENGLISH_NEGATION.search(source_prose) and not _TAMIL_NEGATION.search(prose):
        issues.append("Possible missing negation")
    uppercase_ocr = bool(re.search(r"[A-Za-z]", source_prose)) and source_prose.upper() == source_prose
    words = re.findall(r"\b[A-Za-z]+\b", source_prose)
    caps = re.findall(r"\b[A-Z]{2,}\b", source_prose)
    names = set(caps) & OCR_ACRONYMS
    noisy_case = (sum(word not in OCR_ACRONYMS for word in caps) >= 2
                  or sum(word.istitle() for word in words) > len(words) / 2)
    if not uppercase_ocr and (mode == "book" or not noisy_case):
        names.update(name for name in _NAME.findall(source_prose) if not name.isupper()
                     and name not in {"The", "And", "But", "Then", "When"})
    if any(not re.search(r"(?<!\w)" + re.escape(name) + r"(?![A-Za-z])", prose, re.I) for name in names):
        issues.append("Possible missing name or acronym")
    keys = _sentence_keys(result)
    source_counts = Counter(_sentence_keys(source))
    source_repeats = sum(count - 1 for count in source_counts.values())
    if len(keys) - len(set(keys)) > source_repeats:
        issues.append("Repeated narration sentence")
    source_english = " ".join(re.findall(r"[a-z]+", source_prose.casefold()))
    for fragment in _SENTENCE.split(prose):
        if (not _TAMIL_LETTER.search(fragment)
                and re.search(r"\b[A-Za-z]+(?:[ \t]+[A-Za-z]+){2,}\b", fragment)):
            words = " ".join(re.findall(r"[a-z]+", fragment.casefold()))
            if (narration_style == "natural_tanglish" and len(words.split()) <= 4
                    and f" {words} " not in f" {source_english} "):
                continue
            issues.append("Possible untranslated English passage")
            break
    if len(re.findall(r"\w+", source_prose)) >= 15 and len(result.split()) <= 2:
        issues.append("Narration is unusually short for the source")
    return list(dict.fromkeys(issues))
