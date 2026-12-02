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

import sys

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "email"))
import pvz_email as pvz  # noqa: E402  (shared Peoples Vision Zero email branding)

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


def where_html(m) -> str:
    """In-person place and/or online join link."""
    o, parts = m.get("online"), []
    if m.get("location") and not m["location"].lower().startswith("zoom"):
        parts.append(f"📍 {e(m['location'])}")
    if o:
        extra = " · ".join(filter(None, [o.get("meeting_id") and f"ID {o['meeting_id']}", o.get("passcode") and f"passcode {o['passcode']}"]))
        parts.append(f'💻 <a href="{e(o["url"])}" style="font-weight:700;{pvz.A}">Join on {e(o["service"])}</a>' + (f" ({e(extra)})" if extra else ""))
    return f'<div style="font-size:14px;color:{pvz.TEXT};margin:-4px 0 10px">{" &nbsp;·&nbsp; ".join(parts)}</div>' if parts else ""


def meeting_html(m) -> str:
    st = datetime.fromisoformat(m["start"]) if "T" in m["start"] else datetime.fromisoformat(m["start"][:10])
    when = st.strftime("%a %b %-d") + (st.strftime(" · %-I:%M %p") if "T" in m["start"] else "")
    items = "".join(
        f'<li style="margin:0 0 8px;padding-left:10px;border-left:4px solid {COLORS.get(i["topics"][0], "#ccc")}">{e(i["snippet"])}</li>'
        for i in m["items"][:4])
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 16px">'
            f'<tr><td style="border:2px solid {pvz.INK};padding:14px 16px;font-family:{pvz.FONT}">'
            f'<div style="font-size:14px;color:{pvz.TEXT}"><span style="background:{pvz.YELLOW};color:{pvz.INK};font-weight:700;padding:1px 6px">{e(when)}</span>'
            f' &nbsp;{e(m["agency"])}</div>'
            f'<div style="font-size:19px;font-weight:700;color:{pvz.INK};margin:6px 0 8px">{e(m["body"])}</div>'
            + where_html(m) +
            f'<ul style="list-style:none;padding:0;margin:0 0 10px;font-size:15px;line-height:1.5;color:{pvz.TEXT}">{items}</ul>'
            f'<a href="{e(m["url"])}" style="font-size:15px;font-weight:700;{pvz.A}">Read the agenda →</a>'
            f'</td></tr></table>')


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
        body.append(f'<p style="{pvz.P}">No meetings match your preferences this week.</p>')
    intro = (pvz.title_box("Urbanist Watch") +
             f'<p style="{pvz.P}">Public meetings coming up where street safety, bike lanes, transit, parking and housing '
             f'are on the agenda — in the areas you follow. Show up, comment, and make streets safer.</p>')
    outro = (pvz.button("See every meeting on the map &amp; calendar", SITE) +
             f'<p style="{pvz.P};font-size:14px">Meetings are flagged by searching official agendas for keywords, so always '
             f'check the agenda before you go — times and items can change.</p>')
    return pvz.page(intro + "".join(body) + outro,
                    preheader="Bike lanes, street safety, transit and housing on upcoming agendas near you.",
                    footer_note='You signed up for Urbanist Watch meeting alerts. <br>')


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


def describe_member(mc, list_id, email: str) -> dict | None:
    """Print one subscriber's status and chosen groups (to check the sign-up sync worked)."""
    import hashlib
    h = hashlib.md5(email.strip().lower().encode()).hexdigest()
    try:
        m = mc("GET", f"/lists/{list_id}/members/{h}", params={"fields": "status,interests,merge_fields,tags"})
    except RuntimeError as e:
        print(f"Not found in the audience ({str(e)[:80]})")
        return None
    names = {}
    for c in mc("GET", f"/lists/{list_id}/interest-categories", params={"count": 60})["categories"]:
        for i in mc("GET", f"/lists/{list_id}/interest-categories/{c['id']}/interests", params={"count": 60})["interests"]:
            names[i["id"]] = (c["title"], i["name"])
    print(f"Status: {m['status']}; tags: {[t['name'] for t in m.get('tags', [])]}; MYNC: {m['merge_fields'].get(PREFS['nc_merge_field'])!r}")
    picked = {}
    for iid, on in m.get("interests", {}).items():
        if on and iid in names:
            picked.setdefault(names[iid][0], []).append(names[iid][1])
    for cat, opts in picked.items():
        print(f"  {cat}: {', '.join(opts)}")
    return {"status": m["status"], "picked": picked}


def send_to_mailchimp(html_body, n, send: bool, monthly: bool, only: str | None = None):
    """Recipients: everyone whose 'Urbanist Watch emails' choice is Weekly (or Monthly for the monthly edition)."""
    mc = Mailchimp(os.environ["MAILCHIMP_API_KEY"])
    list_id = os.environ.get("MAILCHIMP_LIST_ID") or mc("GET", "/lists", params={"count": 1})["lists"][0]["id"]
    freq = PREFS["frequency"]["monthly" if monthly else "weekly"]
    cat_id, int_id = interest_id(mc, list_id, PREFS["frequency_category"], freq)
    today = date.today()
    when = f"{today:%B}" if monthly else f"week of {today:%b %-d}"
    conds = [{"condition_type": "Interests", "field": f"interests-{cat_id}", "op": "interestcontains", "value": [int_id]}]
    if only:  # a test send to one subscriber, using their real choices
        conds = [{"condition_type": "EmailAddress", "field": "EMAIL", "op": "is", "value": only.strip().lower()}]
    camp = mc("POST", "/campaigns", json={
        "type": "regular",
        "recipients": {"list_id": list_id, "segment_opts": {"match": "all", "conditions": conds}},
        "settings": {"subject_line": f"Urbanist Watch: meetings coming up ({when})",
                     "preview_text": "Bike lanes, street safety, transit and housing on upcoming agendas near you.",
                     "title": f"{'TEST ' if only else ''}Urbanist Watch {'monthly' if monthly else 'weekly'} {today.isoformat()}",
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
    ap.add_argument("--only", help="send only to this one subscriber (a test of their personalised email)")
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
        if a.only:
            mc = Mailchimp(os.environ["MAILCHIMP_API_KEY"])
            list_id = os.environ.get("MAILCHIMP_LIST_ID") or mc("GET", "/lists", params={"count": 1})["lists"][0]["id"]
            who = describe_member(mc, list_id, a.only)
            if not who or who["status"] != "subscribed":
                print("Not sending: that address isn't a confirmed subscriber yet.")
                sys.exit(1)
            freq = who["picked"].get(PREFS["frequency_category"], [PREFS["frequency"]["weekly"]])
            a.monthly = PREFS["frequency"]["monthly"] in freq
        send_to_mailchimp(build(meetings, monthly=a.monthly), len(meetings), a.send, a.monthly, a.only)


if __name__ == "__main__":
    main()
