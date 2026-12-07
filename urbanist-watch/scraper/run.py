"""Urbanist Watch: collect LA County meeting agendas, flag urbanist items, write the site data.

Run:  python run.py            (writes ../data/meetings.json, urbanist-watch.ics, feed.xml)
      python run.py --only metro,longbeach   (quick test on a few sources)
"""
import argparse
import re
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

import civicclerk
import civicplus
import escribe
import iqm2
import granicus
import legistar
import nc_inbox
import primegov
from tagger import TOPIC_LABELS

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
SITE_URL = os.environ.get("SITE_URL", "https://peoplesvisionzero.org/urbanist-watch")
PAST_DAYS, FUTURE_DAYS = 30, 120
PLATFORMS = {"legistar": legistar, "primegov": primegov, "civicclerk": civicclerk, "civicplus": civicplus, "granicus": granicus, "escribe": escribe, "iqm2": iqm2}
# Bodies worth showing even before their agenda is posted, so people can plan ahead.
import re
KEY_BODIES = re.compile(r"city council|board of (directors|supervisors)|planning|transportation|traffic|mobility|"
                        r"bicycle|pedestrian|parking|public works|housing|land use|transit|sustainab", re.I)


def scan_source(src, start, end):
    mod = PLATFORMS[src["platform"]]
    found, checked = [], 0
    meetings = list(mod.list_meetings(src, start, end))

    def one(m):
        try:
            return mod.scan_meeting(src, m)
        except Exception as e:
            print(f"   ! {src['id']}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        for rec in pool.map(one, meetings):
            if rec is None:
                continue
            checked += 1
            upcoming = (rec["start"] or "")[:10] >= date.today().isoformat()
            if not rec["items"] and not (upcoming and not rec["has_agenda"] and KEY_BODIES.search(rec["body"])):
                continue
            rec["pending"] = not rec["items"]
            rec.update(agency=src["name"], region=src["region"], subregion=src["subregion"])
            found.append(rec)
    return found, checked


def finish(rec, previous, now_iso):
    rec["topics"] = sorted({t for it in rec["items"] for t in it["topics"]})
    rec["first_seen"] = previous.get(rec["id"], {}).get("first_seen", now_iso)
    return rec


# ---------- outputs ----------

def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, b = [], line.encode()
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80:  # don't split a UTF-8 character
            cut -= 1
        out.append(b[:cut].decode())
        b = b" " + b[cut:]
    out.append(b.decode())
    return "\r\n".join(out)


VTIMEZONE = """BEGIN:VTIMEZONE
TZID:America/Los_Angeles
BEGIN:DAYLIGHT
TZOFFSETFROM:-0800
TZOFFSETTO:-0700
TZNAME:PDT
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0700
TZOFFSETTO:-0800
TZNAME:PST
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE"""


def write_ics(meetings, path, calname="Urbanist Watch (LA County)"):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Peoples Vision Zero//Urbanist Watch//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{_ics_escape(calname)}",
             "X-WR-TIMEZONE:America/Los_Angeles", "REFRESH-INTERVAL;VALUE=DURATION:PT12H"]
    lines += VTIMEZONE.split("\n")
    for m in meetings:
        s = m["start"] or ""
        topics = ", ".join(TOPIC_LABELS[t] for t in m["topics"])
        desc = f"Topics: {topics}\n\n" + "\n\n".join(f"• {it['snippet']}" for it in m["items"][:8])
        desc += f"\n\nAgenda: {m['url']}\nMore: {SITE_URL}"
        o = m.get("online")
        if o:
            join = " · ".join(filter(None, [f"Join on {o['service']}: {o['url']}", o.get("meeting_id") and f"Meeting ID {o['meeting_id']}",
                                            o.get("passcode") and f"Passcode {o['passcode']}", o.get("phone") and f"Call in {o['phone']}"]))
            desc = join + "\n\n" + desc
        lines += ["BEGIN:VEVENT", f"UID:{m['id']}@urbanist-watch.peoplesvisionzero.org", f"DTSTAMP:{stamp}"]
        if "T" in s:
            st = datetime.fromisoformat(s)
            lines += [f"DTSTART;TZID=America/Los_Angeles:{st:%Y%m%dT%H%M%S}",
                      f"DTEND;TZID=America/Los_Angeles:{st + timedelta(hours=2):%Y%m%dT%H%M%S}"]
        else:
            d = date.fromisoformat(s[:10])
            lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        lines += [f"SUMMARY:{_ics_escape(m['agency'] + ': ' + m['body'])}",
                  f"DESCRIPTION:{_ics_escape(desc)}",
                  f"LOCATION:{_ics_escape(' / '.join(filter(None, [m['location'], (m.get('online') or {}).get('url')])))}",
                  f"URL:{m['url']}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(_fold(l) for l in lines) + "\r\n")


LA_CITY_LEAF = "LA City Council & commissions"


def slug(name: str) -> str:
    """Same rule as the web page's feedSlug()."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def write_place_feeds(meetings, cfg):
    """One subscribable calendar per place, NC area and region, so people can follow just
    what they picked on the page: data/feeds/<slug>.ics. Every place gets a file (even
    when empty) so a subscription never breaks."""
    ncs = json.load(open(os.path.join(HERE, "nc_councils.json"))).values()
    nc_names = {c["name"] for c in ncs}

    def leaf(m):
        if m["region"] == "City of Los Angeles":
            return m["agency"] if m["agency"] in nc_names else LA_CITY_LEAF
        return m["subregion"]

    groups = {}  # feed name -> set of leaves
    for region, subs in cfg["regions"].items():
        if region == "City of Los Angeles":
            leaves = {LA_CITY_LEAF} | nc_names
            for sub in subs:
                if sub != "Citywide":
                    groups[sub.replace(" (City of LA)", "") + " NCs"] = {c["name"] for c in ncs if c["subregion"] == sub}
        else:
            leaves = set(subs)
            nc_sub = cfg.get("region_ncs", {}).get(region)
            if nc_sub:  # e.g. Westside cities + the City of LA's Westside NCs
                leaves = leaves | {c["name"] for c in ncs if c["subregion"] == nc_sub}
        groups["All " + region] = leaves
        for l in leaves:
            groups[l] = {l}
    out = os.path.join(DATA, "feeds")
    os.makedirs(out, exist_ok=True)
    for name, leaves in groups.items():
        write_ics([m for m in meetings if leaf(m) in leaves], os.path.join(out, slug(name) + ".ics"),
                  f"Urbanist Watch: {name}")
    return len(groups)


def write_rss(meetings, path, today):
    """RSS of upcoming flagged meetings, newest-found first. Mailchimp's
    'RSS-to-email' campaign reads this to send the subscriber digest."""
    upcoming = [m for m in meetings if (m["start"] or "")[:10] >= today.isoformat()]
    upcoming.sort(key=lambda m: m["first_seen"], reverse=True)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
           "<title>Urbanist Watch — LA County</title>", f"<link>{escape(SITE_URL)}</link>",
           "<description>Upcoming public meetings about bike lanes, street safety, transit, parking and housing "
           "across LA County, from Peoples Vision Zero.</description>"]
    for m in upcoming[:60]:
        when = datetime.fromisoformat(m["start"]) if "T" in m["start"] else datetime.fromisoformat(m["start"][:10])
        nice = when.strftime("%a %b %-d") + (when.strftime(", %-I:%M %p") if "T" in m["start"] else "")
        topics = ", ".join(TOPIC_LABELS[t] for t in m["topics"])
        body = (f"<p><b>{escape(nice)}</b> · {escape(m['subregion'])}<br/><i>{escape(topics)}</i></p><ul>"
                + "".join(f"<li>{escape(it['snippet'])}</li>" for it in m["items"][:5]) + "</ul>"
                + f'<p><a href="{escape(m["url"])}">Read the agenda</a></p>')
        pub = datetime.fromisoformat(m["first_seen"])
        out += ["<item>", f"<title>{escape(m['agency'] + ' — ' + m['body'] + ' (' + nice + ')')}</title>",
                f"<link>{escape(m['url'])}</link>", f'<guid isPermaLink="false">{escape(m["id"])}</guid>',
                f"<pubDate>{format_datetime(pub)}</pubDate>",
                f"<description>{escape(body)}</description>", "</item>"]
    out.append("</channel></rss>")
    open(path, "w", encoding="utf-8").write("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated source ids to run")
    args = ap.parse_args()

    cfg = json.load(open(os.path.join(HERE, "sources.json")))
    os.makedirs(DATA, exist_ok=True)
    out_path = os.path.join(DATA, "meetings.json")
    prev = json.load(open(out_path)) if os.path.exists(out_path) else {"meetings": []}
    previous = {m["id"]: m for m in prev.get("meetings", [])}

    today = date.today()
    start, end = today - timedelta(days=PAST_DAYS), today + timedelta(days=FUTURE_DAYS)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    only = set(args.only.split(",")) if args.only else None

    meetings, status = [], []
    import threading
    _inbox_lock, _inbox = threading.Lock(), []

    def inbox_meetings():
        """Read the agenda inbox once per run; NC and city 'inbox' sources share it."""
        with _inbox_lock:
            if not _inbox:
                _inbox.append(nc_inbox.collect(DATA))
        return _inbox[0]

    def run_one(src):
        """Scan one agency. Returns (meetings, status line, log lines)."""
        base = {"name": src["name"], "region": src.get("region"), "subregion": src.get("subregion"),
                "how": "email" if src["platform"] in ("nc_inbox", "inbox") else "website"}
        if src.get("enabled") is False:
            return [], {**base, "ok": None, "note": src.get("_note", "not available yet")}
        try:
            if src["platform"] in ("nc_inbox", "inbox"):
                if not nc_inbox.enabled():
                    return [], {**base, "ok": None, "note": "not set up yet"}
                prefix = "nc-" if src["platform"] == "nc_inbox" else src["id"] + "-"
                found = [m for m in inbox_meetings() if m["id"].startswith(prefix) and (m["items"] or m.get("always"))
                         and start.isoformat() <= (m["start"] or "")[:10] <= end.isoformat()]
                checked = len(found)
            else:
                found, checked = scan_source(src, start, end)
            n = sum(1 for m in found if m["items"])
            print(f"→ {src['name']}: {checked} meetings checked, {n} flagged")
            return found, {**base, "ok": True, "checked": checked, "flagged": n}
        except Exception as e:
            print(f"→ {src['name']}: ! source failed: {e}")
            # keep whatever we had from this source last time rather than dropping it
            return ([m for m in previous.values() if m["id"].startswith(src["id"] + "-")],
                    {**base, "ok": False, "note": str(e)[:200]})

    todo = [s for s in cfg["sources"] if not only or s["id"] in only]
    with ThreadPoolExecutor(max_workers=4) as pool:  # agencies in parallel (each also reads 3 agendas at once)
        for found, st in pool.map(run_one, todo):
            meetings += found
            status.append(st)

    if only:  # partial run: keep the other sources' previous results
        ran = {s["id"] for s in cfg["sources"] if s["id"] in only}
        meetings += [m for m in previous.values() if not any(m["id"].startswith(r + "-") for r in ran)]
        names = {s["name"] for s in status}
        order = [s["name"] for s in cfg["sources"]]
        status += [s for s in prev.get("sources", []) if s["name"] not in names]
        status.sort(key=lambda s: order.index(s["name"]) if s["name"] in order else 99)

    meetings = [finish(m, previous, now_iso) for m in meetings]
    meetings.sort(key=lambda m: m["start"] or "")

    json.dump({
        "generated_at": now_iso,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "regions": cfg["regions"],
        "region_ncs": cfg.get("region_ncs", {}),
        "topics": TOPIC_LABELS,
        "sources": status,
        "meetings": meetings,
    }, open(out_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    flagged = [m for m in meetings if m["items"]]
    write_ics(flagged, os.path.join(DATA, "urbanist-watch.ics"))
    print(f"Wrote {write_place_feeds(flagged, cfg)} per-place calendar feeds to data/feeds/")
    write_rss(flagged, os.path.join(DATA, "feed.xml"), today)
    print(f"\nDone: {len(flagged)} flagged + {len(meetings) - len(flagged)} awaiting agendas, written to data/")
    if any(s["ok"] is False for s in status):
        sys.exit(0)  # don't fail the scheduled job over one flaky agency


if __name__ == "__main__":
    main()
