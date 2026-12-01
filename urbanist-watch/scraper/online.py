"""Find how to attend a meeting online (Zoom, Teams, Webex, Google Meet) and the in-person
place, from agenda text plus any hyperlinks found in the agenda (PDF link annotations, HTML hrefs).

    find_online(text, links) -> {"url", "service", "meeting_id", "passcode", "phone"} or None
    find_in_person(text)     -> "Street address / room" or ""
"""
import re

_SERVICES = [
    ("Zoom", re.compile(r"https?://(?:[\w-]+\.)?zoom(?:gov)?\.(?:us|com)/(?:j|w|my|s|webinar/register)/[^\s<>\"')\]]+", re.I)),
    ("Teams", re.compile(r"https?://teams\.(?:microsoft|live)\.com/(?:l/meetup-join|meet)/[^\s<>\"')\]]+", re.I)),
    ("Webex", re.compile(r"https?://[\w-]+\.webex\.com/[^\s<>\"')\]]+", re.I)),
    ("Google Meet", re.compile(r"https?://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}", re.I)),
]
# "Meeting ID: 123 4567 8901" / "Webinar ID: 893 1234 5678" (Zoom IDs are 9–11 digits)
_ZOOM_ID = re.compile(r"(?:zoom\s+)?(?:meeting|webinar)\s*(?:id|#|number)\s*[:#]?\s*((?:\d[\s-]?){9,11})", re.I)
_PASSCODE = re.compile(r"(?:pass\s?code|password|pwd)\s*[:=]?\s*([A-Za-z0-9!@#$%^&*.]{4,12})\b", re.I)
_PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?(669|346|253|301|312|646|720|213|408|877|888)\)?[\s.-]?(\d{3})[\s.-]?(\d{4})")
_ONLINE_WORDS = re.compile(r"\bzoom\b|teleconference|virtual(?:ly)? meeting|join (?:the meeting )?online|webinar|hybrid", re.I)


def _clean(url: str) -> str:
    return url.rstrip(".,;:?")


def find_online(text: str, links=()) -> dict | None:
    text = text or ""
    blob = "\n".join(list(links) + [text])
    # PDF text often breaks long URLs across lines; re-join "https://…zoom.us/j/123\n4567"
    joined = re.sub(r"(https?://\S+)\n([\w%=&?/.#-]+)(?=\s|$)",
                    lambda m: m[1] + m[2] if re.search(r"[\d=&?/%]", m[2]) and not re.fullmatch(r"\d{3}", m[2]) else m[0], blob)
    out = None
    for service, rx in _SERVICES:
        # Prefer real hyperlinks (exact), then URLs written out in the text.
        hits = [_clean(u) for s in list(links) + [joined] for u in rx.findall(s)]
        if hits:
            out = {"url": hits[0], "service": service}
            break
    mid = _ZOOM_ID.search(text)
    if not out and mid and _ONLINE_WORDS.search(text):
        digits = re.sub(r"\D", "", mid[1])
        out = {"url": f"https://zoom.us/j/{digits}", "service": "Zoom"}
    if not out:
        return None
    if mid:
        d = re.sub(r"\D", "", mid[1])
        out["meeting_id"] = f"{d[:3]} {d[3:-4]} {d[-4:]}"  # Zoom style: 845 1234 5678
    pc = _PASSCODE.search(text)
    if pc and not pc[1].lower().startswith(("http", "the", "for", "and")):
        out["passcode"] = pc[1]
    ph = _PHONE.search(text) if out["service"] == "Zoom" else None
    if ph:
        out["phone"] = f"({ph[1]}) {ph[2]}-{ph[3]}"
    return out


# In-person place, for agendas that only give it in the text (Neighborhood Council PDFs).
_LOC_LABEL = re.compile(
    r"(?:in[- ]person\s+(?:meeting\s+)?(?:location|at)|meeting\s+location|location|place|address|venue)\s*[:\-–]\s*(.{6,140})", re.I)
_ADDRESS = re.compile(
    r"\b\d{2,6}\s+(?:[NSEW]\.?\s+)?[A-Z0-9][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,4}\s+"
    r"(?:St(?:reet)?|Ave(?:nue)?|Blvd|Boulevard|Rd|Road|Dr(?:ive)?|Way|Pl(?:ace)?|Ln|Lane|Ct|Court|Pkwy|Hwy|Terrace)\b\.?"
    r"(?:,?\s*(?:Suite|Ste\.?|Room|Rm\.?|#)\s*[\w-]+)?(?:,?\s*[A-Z][a-zA-Z ]+,?\s*(?:CA|California)\.?(?:\s*\d{5})?)?")


def find_in_person(text: str) -> str:
    head = (text or "")[:4000]
    m = _LOC_LABEL.search(head)
    if m:
        line = m[1].split("\n")[0].strip(" .")
        if not re.search(r"zoom|virtual|online|https?://|teleconference", line, re.I) and re.search(r"\d", line):
            return " ".join(line.split())
    a = _ADDRESS.search(head)
    return " ".join(a[0].split()) if a else ""
