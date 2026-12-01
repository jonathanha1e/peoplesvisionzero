"""Granicus media portal ({client}.granicus.com/ViewPublisher.php). Uses the per-view agenda RSS
feed; set "views" to the view_ids that carry current meetings."""
import re
from datetime import date, datetime

import agenda_doc
from fetch import get

_ITEM = re.compile(r"<item>(.*?)</item>", re.S)


def _tag(xml, name):
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", xml, re.S)
    return re.sub(r"<!\[CDATA\[|\]\]>", "", m[1]).strip() if m else ""


def list_meetings(src, start: date, end: date):
    skip = [s.lower() for s in src.get("skip_bodies", [])]
    seen = set()
    for v in src.get("views", [1]):
        try:
            xml = get(f"https://{src['client']}.granicus.com/ViewPublisherRSS.php", params={"view_id": v, "mode": "agendas"}).text
        except Exception as e:
            print(f"   ! {src.get('id')} view {v}: {e}")
            continue
        for it in _ITEM.findall(xml):
            parts = re.search(r"yr='(\d+)' mo='(\d+)' day='(\d+)' hr='(\d+)' min='(\d+)'", it)
            if not parts:
                continue
            yr, mo, dy, hr, mi = map(int, parts.groups())
            when = datetime(yr, mo, dy, hr, mi)
            title = re.sub(r"\s+-\s+\w{3} \d{1,2}, \d{4}\s*$", "", _tag(it, "title")).strip()
            link = _tag(it, "link").replace("&amp;", "&")
            key = re.search(r"(?:event_id|clip_id)=(\d+)", link)
            if not key or key[0] in seen or not (start <= when.date() <= end):
                continue
            seen.add(key[0])
            if agenda_doc.SKIP_TITLE.search(title) or any(s in title.lower() for s in skip):
                continue
            yield {"id": key[0].replace("=", ""), "start": when.isoformat() if (hr or mi) else when.date().isoformat(),
                   "title": title, "url": link}


def scan_meeting(src, m) -> dict:
    doc = {"items": [], "online": None, "location": ""}
    try:
        doc = agenda_doc.read(m["url"])
    except Exception as e:
        print(f"   ! {src['id']} agenda: {e}")
    for it in doc["items"]:
        it["url"] = m["url"]
    return {"id": f"{src['id']}-{m['id']}", "body": m["title"], "start": m["start"],
            "location": doc["location"], "online": doc["online"], "url": m["url"], "agenda_url": m["url"],
            "has_agenda": True, "items": doc["items"]}
