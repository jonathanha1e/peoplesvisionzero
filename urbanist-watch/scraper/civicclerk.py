"""CivicClerk (CivicPlus) meetings API — {client}.api.civicclerk.com. Times are local wall-clock
times even though they end in "Z"."""
from datetime import date

import agenda_doc
from fetch import get

API = "https://{client}.api.civicclerk.com/v1"
PORTAL = "https://{client}.portal.civicclerk.com"


def list_meetings(src, start: date, end: date):
    api = API.format(client=src["client"])
    params = {"$filter": f"startDateTime ge {start.isoformat()}T00:00:00Z and startDateTime le {end.isoformat()}T23:59:59Z",
              "$orderby": "startDateTime", "$top": 500}
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    for ev in get(api + "/Events", params=params).json().get("value", []):
        name = (ev.get("eventName") or "").strip()
        if agenda_doc.SKIP_TITLE.search(name) or any(s in name.lower() for s in skip):
            continue
        if any("cancel" in (f.get("name") or "").lower() for f in ev.get("publishedFiles") or []):
            continue
        yield ev


def scan_meeting(src, ev) -> dict:
    api, portal = API.format(client=src["client"]), PORTAL.format(client=src["client"])
    files = [f for f in ev.get("publishedFiles") or [] if (f.get("type") or "").lower().startswith("agenda")]
    files.sort(key=lambda f: ("packet" in (f.get("type") or "").lower(), f.get("sort") or 0))  # the agenda, not the 500-page packet
    page = f"{portal}/event/{ev['id']}/files"
    doc = {"items": [], "online": None, "location": ""}
    agenda_url = None
    if files:
        agenda_url = f"{api}/Meetings/GetMeetingFileStream(fileId={files[0]['fileId']},plainText=false)"
        try:
            doc = agenda_doc.read(agenda_url)
        except Exception as e:
            print(f"   ! {src['id']} agenda: {e}")
    loc = ev.get("eventLocation") or {}
    where = ", ".join(filter(None, [loc.get("address1"), loc.get("address2"), loc.get("city")]))
    for it in doc["items"]:
        it["url"] = page
    return {
        "id": f"{src['id']}-{ev['id']}",
        "body": (ev.get("eventName") or ev.get("categoryName") or "").strip(),
        "start": ev["startDateTime"][:19],
        "location": where or doc["location"],
        "online": doc["online"],
        "url": page, "agenda_url": agenda_url,
        "has_agenda": bool(files), "items": doc["items"],
    }
