"""PrimeGov public portal API — used by the City of LA, Long Beach and others."""
from datetime import date, datetime

from fetch import get, html_links, html_to_text, pdf_links, pdf_to_text
from online import find_in_person, find_online
from tagger import split_blocks, tag_blocks

BASE = "https://{client}.primegov.com"


def list_meetings(src, start: date, end: date):
    base = BASE.format(client=src["client"])
    meetings = {}
    urls = [f"{base}/api/v2/PublicPortal/ListUpcomingMeetings"]
    for y in sorted({start.year, end.year}):
        urls.append(f"{base}/api/v2/PublicPortal/ListArchivedMeetings?year={y}")
    for u in urls:
        try:
            for m in get(u).json():
                meetings[m["id"]] = m
        except Exception as e:
            print(f"   ! {u}: {e}")
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    for m in sorted(meetings.values(), key=lambda m: m["dateTime"]):
        d = datetime.fromisoformat(m["dateTime"]).date()
        if not (start <= d <= end):
            continue
        if any(s in (m.get("title") or "").lower() for s in skip):
            continue
        if "cancel" in (m.get("title") or "").lower():
            continue
        yield m


def _pick_doc(m):
    docs = [d for d in m.get("documentList", []) if "agenda" in (d.get("templateName") or "").lower()]
    html = [d for d in docs if d.get("compileOutputType") == 3]
    pdf = [d for d in docs if d.get("compileOutputType") == 1]
    return (html or [None])[0], (pdf or [None])[0]


def scan_meeting(src, m) -> dict:
    base = BASE.format(client=src["client"])
    html_doc, pdf_doc = _pick_doc(m)
    doc = html_doc or pdf_doc
    page = f"{base}/Portal/Meeting?meetingTemplateId={doc['templateId']}" if doc else f"{base}/public/portal"
    pdf_url = (f"{base}/Public/CompiledDocument?meetingTemplateId={pdf_doc['templateId']}&compileOutputType=1"
               if pdf_doc else None)
    items, online, links, text = [], None, [], ""
    try:
        if html_doc:
            raw = get(page).text
            text, links = html_to_text(raw), html_links(raw)
        elif pdf_url:
            blob = get(pdf_url).content
            text, links = pdf_to_text(blob), pdf_links(blob)
        items = tag_blocks(split_blocks(text))
        online = find_online(text[:15000], links)
    except Exception as e:
        print(f"   ! agenda failed for {m.get('title')}: {e}")
    for it in items:
        it["url"] = page if doc else None
    return {
        "id": f"{src['id']}-{m['id']}",
        "body": (m.get("title") or "").strip(),
        "start": m["dateTime"],
        "location": " ".join((m.get("location") or "").split()) or find_in_person(text),
        "online": online,
        "url": page,
        "agenda_url": pdf_url,
        "has_agenda": bool(doc),
        "items": items,
    }
