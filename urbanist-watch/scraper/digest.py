"""Weekly Urbanist Watch email, personalised per subscriber by Mailchimp.

One email is built with Mailchimp "conditional merge tags": each meeting is
wrapped so it only shows to subscribers whose preferences (area groups,
topic groups, 7/30-day look-ahead, and their own neighborhood council)
match it. Mailchimp's *|UPDATE_PROFILE|* link lets people edit preferences.

    python digest.py --preview            # writes data/digest-preview.html (as a sample subscriber sees it)
    python digest.py --mailchimp          # creates the campaign as a DRAFT in Mailchimp
    python digest.py --mailchimp --send   # creates it and sends it

Needs GitHub secrets: MAILCHIMP_API_KEY (and optionally MAILCHIMP_LIST_ID).
"""
import argparse
import html
import json
import os
from datetime import date, datetime, timedelta

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
PREFS = json.load(open(os.path.join(HERE, "email_prefs.json")))
SITE = os.environ.get("SITE_URL", "https://peoplesvisionzero.org/urbanist-watch")
FROM_NAME = "Peoples Vision Zero"
REPLY_TO = "contact@peoplesvisionzero.org"
COLORS = {"bike": "#1f77b4", "safety": "#c0122f", "transit": "#2a9d55", "parking": "#7a4fc9",
          "housing": "#d9730d", "publicspace": "#0f8b8d"}
e = html.escape


def area_of(m) -> str | None:
    for name, rule in PREFS["areas"].items():
        if m["subregion"] in rule.get("subregions", []):
            return name
        if m["region"] == "City of Los Angeles":
            is_board = m["agency"] == "City of Los Angeles"
            if rule.get("la_city_boards") and is_board:
                return name
            if not is_board and rule.get("nc_subregion") == m["subregion"]:
                return name
    return None


def meeting_html(m) -> str:
    st = datetime.fromisoformat(m["start"]) if "T" in m["start"] else datetime.fromisoformat(m["start"][:10])
    when = st.strftime("%a %b %-d") + (st.strftime(" · %-I:%M %p") if "T" in m["start"] else "")
    items = "".join(
        f'<li style="margin:0 0 6px;padding-left:8px;border-left:3px solid {COLORS.get(i["topics"][0], "#ccc")}">{e(i["snippet"])}</li>'
        for i in m["items"][:4])
    return (f'<div style="border:1px solid #e3e4e8;border-radius:10px;padding:12px 14px;margin:0 0 10px">'
            f'<div style="font-size:13px;color:#5d6068"><b style="color:#1b1b1f">{e(when)}</b> · {e(m["agency"])}</div>'
            f'<div style="font-size:16px;font-weight:700;margin:2px 0 6px">{e(m["body"])}</div>'
            f'<ul style="list-style:none;padding:0;margin:0 0 8px;font-size:14px;color:#2b2d33">{items}</ul>'
            f'<a href="{e(m["url"])}" style="font-size:13px;color:#1b1b1f">Read the agenda →</a></div>')


def wrap(m, block: str, monthly: bool = False) -> str:
    """Mailchimp conditions: (area group OR my-NC field) AND topic group AND look-ahead (weekly only)."""
    ac, tc, lc = PREFS["areas_category"], PREFS["topics_category"], PREFS["lookahead_category"]
    topics = ",".join(PREFS["topics"][t] for t in m["topics"])
    out = f"*|INTERESTED:{tc}:{topics}|*{block}*|END:INTERESTED|*"
    if m["days_out"] > 7 and not monthly:
        out = f"*|INTERESTED:{lc}:{PREFS['lookahead']['30']}|*{out}*|END:INTERESTED|*"
    area = area_of(m)
    nc_test = ""
    if m["region"] == "City of Los Angeles" and m["agency"] != "City of Los Angeles":
        nc_test = f"*|IF:{PREFS['nc_merge_field']}={m['agency']}|*{out}*|END:IF|*"
    return f"*|INTERESTED:{ac}:{area}|*{out}*|ELSE:|*{nc_test}*|END:INTERESTED|*" if area else nc_test


def matches(m, p) -> bool:
    """Same rules as wrap(), evaluated in Python for the preview."""
    area_ok = area_of(m) in p["areas"] or m["agency"] == p.get("nc")
    return area_ok and any(t in p["topics"] for t in m["topics"]) and m["days_out"] <= int(p["lookahead"])


def build(meetings, preview_prefs=None, monthly=False) -> str:
    body = []
    for m in meetings:
        if preview_prefs is None:
            body.append(wrap(m, meeting_html(m), monthly))
        elif matches(m, preview_prefs):
            body.append(meeting_html(m))
    if preview_prefs is not None and not body:
        body.append('<p style="color:#5d6068">No meetings match your preferences this week.</p>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body style="margin:0;background:#f6f6f4">
<div style="max-width:620px;margin:0 auto;padding:20px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1b1b1f">
  <div style="background:#1b1b1f;color:#fff;border-radius:12px;padding:18px 20px;margin-bottom:16px">
    <div style="font-size:22px;font-weight:800">Urbanist <span style="color:#F5C800">Watch</span></div>
    <div style="font-size:14px;color:#cfd2d8;margin-top:4px">Upcoming meetings on street safety, transit, parking and housing in the areas you follow.</div>
  </div>
  {''.join(body)}
  <p style="font-size:14px;margin:18px 0"><a href="{SITE}" style="color:#1b1b1f;font-weight:700">See every meeting on the map and calendar →</a></p>
  <p style="font-size:12.5px;color:#5d6068;line-height:1.6">You're getting this because you signed up for Urbanist Watch alerts from Peoples Vision Zero.
  Meetings are flagged by searching official agendas for keywords — always check the agenda before you go.<br>
  <a href="*|UPDATE_PROFILE|*" style="color:#1b1b1f">Change your areas, topics, how often, or the PVZ newsletter</a> ·
  <a href="*|UPDATE_PROFILE|*" style="color:#5d6068">Stop Urbanist Watch emails</a> · <a href="*|UNSUB|*" style="color:#5d6068">Unsubscribe from everything</a></p>
</div></body></html>"""


class Mailchimp:
    def __init__(self, key):
        self.base = f"https://{key.split('-')[-1]}.api.mailchimp.com/3.0"
        self.s = requests.Session()
        self.s.auth = ("urbanist-watch", key)

    def __call__(self, method, path, **kw):
        r = self.s.request(method, self.base + path, timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Mailchimp {method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.text else {}


def interest_id(mc, list_id, category, name):
    cats = mc("GET", f"/lists/{list_id}/interest-categories", params={"count": 60})["categories"]
    cat = next(c for c in cats if c["title"] == category)
    ints = mc("GET", f"/lists/{list_id}/interest-categories/{cat['id']}/interests", params={"count": 60})["interests"]
    return cat["id"], next(i["id"] for i in ints if i["name"] == name)


def send_to_mailchimp(html_body, n, send: bool, monthly: bool):
    """Recipients: everyone whose 'Urbanist Watch emails' choice is Weekly (or Monthly for the monthly edition)."""
    mc = Mailchimp(os.environ["MAILCHIMP_API_KEY"])
    list_id = os.environ.get("MAILCHIMP_LIST_ID") or mc("GET", "/lists", params={"count": 1})["lists"][0]["id"]
    freq = PREFS["frequency"]["monthly" if monthly else "weekly"]
    cat_id, int_id = interest_id(mc, list_id, PREFS["frequency_category"], freq)
    today = date.today()
    when = f"{today:%B}" if monthly else f"week of {today:%b %-d}"
    camp = mc("POST", "/campaigns", json={
        "type": "regular",
        "recipients": {"list_id": list_id, "segment_opts": {"match": "all", "conditions": [
            {"condition_type": "Interests", "field": f"interests-{cat_id}", "op": "interestcontains", "value": [int_id]}]}},
        "settings": {"subject_line": f"Urbanist Watch: meetings coming up ({when})",
                     "preview_text": "Bike lanes, street safety, transit and housing on upcoming agendas near you.",
                     "title": f"Urbanist Watch {'monthly' if monthly else 'weekly'} {today.isoformat()}",
                     "from_name": FROM_NAME, "reply_to": REPLY_TO},
    })
    mc("PUT", f"/campaigns/{camp['id']}/content", json={"html": html_body})
    count = mc("GET", f"/campaigns/{camp['id']}", params={"fields": "recipients.recipient_count"})["recipients"].get("recipient_count", 0)
    if send and count:
        mc("POST", f"/campaigns/{camp['id']}/actions/send")
        print(f"Sent {freq.lower()} campaign {camp['id']} ({n} meetings) to {count} subscribers.")
    else:
        print(f"Created DRAFT {freq.lower()} campaign {camp['id']} ({n} meetings, {count} recipients right now). "
              "Review and send it in Mailchimp.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--mailchimp", action="store_true")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--monthly", action="store_true", help="the monthly edition (30 days, for 'Monthly' subscribers)")
    ap.add_argument("--data", default=os.path.join(DATA, "meetings.json"))
    a = ap.parse_args()

    today = date.today()
    meetings = []
    for m in json.load(open(a.data))["meetings"]:
        d = date.fromisoformat(m["start"][:10])
        if m["items"] and today <= d <= today + timedelta(days=30):
            meetings.append({**m, "days_out": (d - today).days})

    if a.preview:
        sample = {"areas": list(PREFS["areas"]), "topics": list(PREFS["topics"]), "lookahead": "30"}
        open(os.path.join(DATA, "digest-preview.html"), "w", encoding="utf-8").write(build(meetings, sample))
        open(os.path.join(DATA, "digest-mailchimp.html"), "w", encoding="utf-8").write(build(meetings))
        print(f"Wrote data/digest-preview.html and data/digest-mailchimp.html ({len(meetings)} meetings)")
    if a.mailchimp:
        if not meetings:
            print("No upcoming flagged meetings; not creating an email this week.")
            return
        send_to_mailchimp(build(meetings, monthly=a.monthly), len(meetings), a.send, a.monthly)


if __name__ == "__main__":
    main()
