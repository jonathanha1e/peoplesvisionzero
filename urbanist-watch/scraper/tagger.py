"""Finds urbanist topics (bike lanes, parking, housing...) in agenda text.

Matching is a triage filter, not a judgment: it flags agenda items that
mention a term, with a snippet of context, so a person can read them.
"""
import json
import os
import re

_PATH = os.path.join(os.path.dirname(__file__), "topics.json")

with open(_PATH, encoding="utf-8") as f:
    _RAW = {k: v for k, v in json.load(f).items() if not k.startswith("_")}

TOPIC_LABELS = {k: v["label"] for k, v in _RAW.items()}


def _phrase_re(terms):
    # Longest first so "protected bike lane" wins over "bike".
    terms = sorted({t.strip().lower() for t in terms if t.strip()}, key=len, reverse=True)
    if not terms:
        return None
    alts = "|".join(re.escape(t).replace(r"\ ", r"[\s\-]+") for t in terms)
    return re.compile(r"(?<![\w])(" + alts + r")(?![\w])", re.IGNORECASE)


_TOPICS = {
    key: {"re": _phrase_re(v["terms"]), "exclude": _phrase_re(v.get("exclude", []))}
    for key, v in _RAW.items()
}

# Boilerplate that mentions our terms on every single agenda (ADA notices,
# directions to the meeting, etc). Paragraphs matching these are ignored.
# Closed-session real-estate/legal items: never public-input items, always skip.
_CLOSED = re.compile(r"negotiating part|closed session|conference with (?:real property|legal)|under negotiation", re.I)

_BOILERPLATE = re.compile(
    r"americans with disabilities|reasonable accommodation|validated parking|parking is available|"
    r"free parking|parking validation|public parking|bike racks are available|accessible by|"
    r"take (?:metro|the bus)|served by metro|bus lines? \d|metro (?:bus|rail) lines?|"
    r"posted at|public comment|zoom|teleconference|translation",
    re.IGNORECASE,
)


def tag_text(text: str) -> dict[str, list[str]]:
    """Returns {topic_key: [matched terms]} for one block of text."""
    found: dict[str, list[str]] = {}
    if not text:
        return found
    for key, t in _TOPICS.items():
        if not t["re"]:
            continue
        clean = t["exclude"].sub(" ", text) if t["exclude"] else text
        terms = {" ".join(m.group(1).lower().split()) for m in t["re"].finditer(clean)}
        if terms:
            found[key] = sorted(terms)
    return found


def snippet(text: str, terms: list[str], width: int = 320) -> str:
    """A short excerpt of `text` centred on the first matched term."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= width:
        return text
    pos = min((text.lower().find(t) for t in terms if t in text.lower()), default=0)
    start = max(0, pos - width // 3)
    end = min(len(text), start + width)
    return ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")


def split_blocks(text: str) -> list[str]:
    """Splits a full agenda (PDF/HTML text) into item-sized paragraphs.

    Agenda items are usually separated by blank lines or start with a
    number like "4." / "(c)" / "26-1234". Very short fragments are merged
    into the block before them so a title and its description stay together.
    """
    text = text.replace("\r", "")
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:\d{1,3}[.)]|[A-Z][.)]|\([a-z0-9]{1,3}\)|\d{2}-\d{3,6})\s)", text)
    blocks: list[str] = []
    for p in parts:
        p = re.sub(r"[ \t]+", " ", p).strip()
        if not p:
            continue
        if blocks and len(p) < 60:
            blocks[-1] += " " + p
        else:
            blocks.append(p)
    return blocks


def tag_blocks(blocks: list[str], max_items: int = 25) -> list[dict]:
    """Tags each block; returns matched items as {title, topics, terms, snippet}."""
    items = []
    seen = set()
    for b in blocks:
        if (_BOILERPLATE.search(b) and len(b) < 700) or _CLOSED.search(b):
            continue
        hits = tag_text(b)
        if not hits:
            continue
        terms = sorted({t for v in hits.values() for t in v})
        snip = snippet(b, terms)
        key = snip[:120].lower()
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": None, "topics": sorted(hits), "terms": terms, "snippet": snip})
        if len(items) >= max_items:
            break
    return items
