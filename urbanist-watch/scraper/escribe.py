"""eSCRIBE meetings portal (pub-{client}.escribemeetings.com)."""
import html
import re
from datetime import date

import agenda_doc
from fetch import get

BASE = "https://pub-{client}.escribemeetings.com"


def list_meetings(src, start: date, end: date):
    import requests
    base = BASE.format(client=src["client"])
    r = requests.post(f"{base}/MeetingsCalendarView.aspx/GetCalendarMeetings", timeout=60,
                      headers={"User-Agent": "Mozilla/5.0 (UrbanistWatch)", "Content-Type": "application/json"},
                      json={"calendarStartDate": start.isoformat(), "calendarEndDate": end.isoformat()})
    r.raise_for_status()
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    for m in r.json().get("d", []):
        name = (m.get("MeetingName") or "").strip()
        if agenda_doc.SKIP_TITLE.search(name) or any(s in name.lower() for s in skip):
            continue
        if (m.get("LanguageName") or "English") != "English":
            continue
        yield m


def scan_meeting(src, m) -> dict:
    base = BASE.format(client=src["client"])
    # The PDF downloads are bot-protected; the HTML agenda page is public.
    has = any((d.get("Type") or "").lower().startswith(("agenda", "postagenda")) for d in m.get("MeetingDocumentLink") or []) or m.get("HasAgenda")
    agenda_url = f"{base}/Meeting.aspx?Id={m['ID']}&Agenda=Agenda&lang=English" if has else None
    doc = {"items": [], "online": None, "location": ""}
    if agenda_url:
        try:
            doc = agenda_doc.read(agenda_url)
        except Exception as e:
            print(f"   ! {src['id']} agenda: {e}")
    for it in doc["items"]:
        it["url"] = m["Url"]
    desc = html.unescape(re.sub(r"<br\s*/?>", ", ", m.get("Description") or "")).strip(", ")
    return {"id": f"{src['id']}-{m['ID'][:12]}", "body": (m.get("MeetingName") or "").title(),
            "start": m["StartDate"].replace("/", "-").replace(" ", "T"),
            "location": re.sub(r"<[^>]+>", "", desc) or m.get("Location") or doc["location"],
            "online": doc["online"], "url": m["Url"], "agenda_url": agenda_url,
            "has_agenda": bool(agenda_url), "items": doc["items"]}
