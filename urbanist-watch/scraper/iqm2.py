"""iQM2 (Granicus) portal ({client}.iqm2.com). Reads the meeting-calendar feed of published agendas."""
import html
import re
from datetime import date, datetime

import agenda_doc
from fetch import get

_ENTRY = re.compile(r"<h2>(.*?) - Agenda - (\w{3} \d{1,2}, \d{4}(?: \d{1,2}:\d{2} [AP]M)?)</h2>(.*?)</div>", re.S)


def list_meetings(src, start: date, end: date):
    r = get(f"https://{src['client']}.iqm2.com/Services/RSS.aspx", params={"Feed": "Calendar"})
    text = r.content.decode("utf-16", errors="replace") if r.content[:2] in (b"\xff\xfe", b"\xfe\xff") else r.text
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    seen = set()
    for body, when, rest in _ENTRY.findall(text):
        body = html.unescape(body).strip()
        try:
            dt = datetime.strptime(when, "%b %d, %Y %I:%M %p")
        except ValueError:
            dt = datetime.strptime(when, "%b %d, %Y")
        detail = re.search(r"Detail_Meeting\.aspx\?ID=(\d+)", rest)
        pdf = re.search(r"FileOpen\.aspx\?Type=14&(?:amp;)?ID=(\d+)", rest) or re.search(r"FileOpen\.aspx\?Type=1&(?:amp;)?ID=(\d+)", rest)
        if not detail or detail[1] in seen or not (start <= dt.date() <= end):
            continue
        seen.add(detail[1])
        if agenda_doc.SKIP_TITLE.search(body) or any(s in body.lower() for s in skip):
            continue
        base = f"https://{src['client']}.iqm2.com/Citizens"
        yield {"id": detail[1], "body": body, "start": dt.isoformat() if dt.hour or dt.minute else dt.date().isoformat(),
               "url": f"{base}/Detail_Meeting.aspx?ID={detail[1]}",
               "agenda_url": f"{base}/FileOpen.aspx?Type={'14' if 'Type=14' in pdf[0] else '1'}&ID={pdf[1]}" if pdf else None}


def scan_meeting(src, m) -> dict:
    doc = {"items": [], "online": None, "location": ""}
    try:
        doc = agenda_doc.read(m["agenda_url"] or m["url"])
    except Exception as e:
        print(f"   ! {src['id']} agenda: {e}")
    for it in doc["items"]:
        it["url"] = m["url"]
    return {"id": f"{src['id']}-{m['id']}", "body": m["body"], "start": m["start"], "location": doc["location"],
            "online": doc["online"], "url": m["url"], "agenda_url": m["agenda_url"], "has_agenda": True, "items": doc["items"]}
