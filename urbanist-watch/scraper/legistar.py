"""Legistar (Granicus) public Web API — used by LA Metro, LA County and many cities.

Docs: https://webapi.legistar.com/Help
"""
from datetime import date, datetime

from fetch import get, pdf_links, pdf_to_text
from online import find_online
from tagger import _CLOSED, split_blocks, tag_blocks, tag_text, snippet

API = "https://webapi.legistar.com/v1/{client}"
_PROCEDURAL = ("public comment", "call to order", "roll call", "adjourn", "page break",
               "instrucciones", "comentarios", "approval of minutes", "consent calendar")


def _start(ev) -> str:
    d = ev["EventDate"][:10]
    t = (ev.get("EventTime") or "").strip()
    try:
        return datetime.strptime(f"{d} {t}", "%Y-%m-%d %I:%M %p").isoformat()
    except ValueError:
        return d


def list_meetings(src, start: date, end: date):
    url = API.format(client=src["client"]) + "/events"
    params = {
        "$filter": f"EventDate ge datetime'{start.isoformat()}' and EventDate le datetime'{end.isoformat()}'",
        "$orderby": "EventDate",
        "$top": 1000,
    }
    events = get(url, params=params).json()
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    for ev in events:
        body = (ev.get("EventBodyName") or "").strip()
        if any(s in body.lower() for s in skip):
            continue
        if (ev.get("EventAgendaStatusName") or "").lower() in ("cancelled", "canceled"):
            continue
        yield ev


def scan_meeting(src, ev) -> dict:
    client = src["client"]
    items = []
    raw = get(API.format(client=client) + f"/events/{ev['EventId']}/eventitems",
              params={"AgendaNote": 1}).json()
    for it in raw:
        title = " ".join(filter(None, [it.get("EventItemTitle"), it.get("EventItemMatterName")]))
        title = " ".join(title.split())
        if not title or len(title) < 12 or title.lower().startswith(_PROCEDURAL) or _CLOSED.search(title):
            continue
        hits = tag_text(title)
        if not hits:
            continue
        terms = sorted({t for v in hits.values() for t in v})
        url = None
        if it.get("EventItemMatterId"):
            url = (f"https://{client}.legistar.com/LegislationDetail.aspx?"
                   f"ID={it['EventItemMatterId']}&GUID={it.get('EventItemMatterGuid', '')}")
        items.append({
            "title": it.get("EventItemAgendaNumber") and f"Item {it['EventItemAgendaNumber']}" or None,
            "topics": sorted(hits), "terms": terms, "snippet": snippet(title, terms), "url": url,
        })

    # Online link: event comment/location first, then the agenda PDF's first pages.
    # Some agencies only post a PDF, without itemised data; then we tag items from it too.
    head = " ".join(filter(None, [ev.get("EventLocation"), ev.get("EventComment")]))
    online = find_online(head)
    if ev.get("EventAgendaFile") and (not raw or not online):
        try:
            blob = get(ev["EventAgendaFile"]).content
            text = pdf_to_text(blob, max_pages=None if not raw else 4)
            online = online or find_online(text[:15000], pdf_links(blob))
            if not raw:
                items = tag_blocks(split_blocks(text))
        except Exception as e:  # a bad PDF shouldn't stop the run
            print(f"   ! PDF failed for {ev['EventBodyName']}: {e}")

    return {
        "id": f"{src['id']}-{ev['EventId']}",
        "body": ev.get("EventBodyName", "").strip(),
        "start": _start(ev),
        "location": " ".join((ev.get("EventLocation") or "").split()),
        "online": online,
        "url": ev.get("EventInSiteURL") or f"https://{client}.legistar.com/Calendar.aspx",
        "agenda_url": ev.get("EventAgendaFile"),
        "has_agenda": bool(raw or ev.get("EventAgendaFile")),
        "items": items,
    }
