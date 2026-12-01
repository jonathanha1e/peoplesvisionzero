"""Read one agenda document (PDF or web page) and pull out what we need from it:
flagged items, online join link, in-person place, and the start time if the listing lacked one."""
import re

from fetch import get, html_links, html_to_text, pdf_links, pdf_to_text
from online import find_in_person, find_online
from tagger import split_blocks, tag_blocks

# Duplicate translated agendas and "dark" (no meeting) notices aren't separate meetings.
SKIP_TITLE = re.compile(r"espa[nñ]ol|en espan|spanish|chinese|translated|中文|會議|\bdark\b|cancel", re.I)

_TIME = re.compile(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?\s*m\b\.?", re.I)


def read(url: str) -> dict:
    r = get(url)
    ctype = r.headers.get("content-type", "").lower()
    if "pdf" in ctype or r.content[:4] == b"%PDF":
        text, links = pdf_to_text(r.content, max_pages=30), pdf_links(r.content)
    else:
        text, links = html_to_text(r.text), html_links(r.text)
    return {"text": text, "items": tag_blocks(split_blocks(text)),
            "online": find_online(text[:15000], links), "location": find_in_person(text)}


def time_in(text: str) -> str | None:
    """First clock time on the agenda's front page, as HH:MM (24h)."""
    m = _TIME.search((text or "")[:2500])
    if not m:
        return None
    h = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0)
    return f"{h:02d}:{m[2] or '00'}"


def with_time(day: str, text: str) -> str:
    t = time_in(text)
    return f"{day}T{t}:00" if t else day
