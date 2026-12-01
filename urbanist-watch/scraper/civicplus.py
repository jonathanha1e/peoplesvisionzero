"""CivicPlus "Agenda Center" ({city website}/AgendaCenter). Listing has dates only; the start
time comes from the agenda itself."""
import html
import re
from datetime import date, datetime

import agenda_doc
from fetch import get

_ROW = re.compile(r'href="(/AgendaCenter/ViewFile/Agenda/_(\d{8})-(\d+))"[^>]*>\s*(.*?)\s*</a>', re.S)


def list_meetings(src, start: date, end: date):
    base = src["url"].rstrip("/")
    r = get(f"{base}/AgendaCenter/Search/", params={
        "term": "", "CIDs": "all", "startDate": start.strftime("%m/%d/%Y"), "endDate": end.strftime("%m/%d/%Y"),
        "dateRange": "", "dateSelector": ""})
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    seen = set()
    for path, mdy, aid, title in _ROW.findall(r.text):
        if aid in seen:
            continue
        seen.add(aid)
        title = html.unescape(re.sub(r"<[^>]+>", "", title)).strip()
        d = datetime.strptime(mdy, "%m%d%Y").date()
        if not (start <= d <= end) or agenda_doc.SKIP_TITLE.search(title) or any(s in title.lower() for s in skip):
            continue
        yield {"id": aid, "date": d.isoformat(), "title": title, "url": base + path}


def scan_meeting(src, m) -> dict:
    doc = {"items": [], "online": None, "location": "", "text": ""}
    try:
        doc = agenda_doc.read(m["url"])
    except Exception as e:
        print(f"   ! {src['id']} agenda: {e}")
    for it in doc["items"]:
        it["url"] = m["url"]
    body = re.sub(r"(?i)\s*[-–]?\s*\b(regular|special|adjourned)?\s*(meeting)?\s*agenda\b.*$", "", m["title"]).strip() or m["title"]
    return {
        "id": f"{src['id']}-{m['id']}", "body": body,
        "start": agenda_doc.with_time(m["date"], doc["text"]),
        "location": doc["location"], "online": doc["online"],
        "url": m["url"], "agenda_url": m["url"], "has_agenda": True, "items": doc["items"],
    }
