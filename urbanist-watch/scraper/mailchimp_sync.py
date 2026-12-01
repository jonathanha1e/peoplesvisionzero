"""Turn website sign-ups into Mailchimp preferences.

The website's sign-up form stores the visitor's choices in a hidden text field
(UWPREFS), e.g.  "a=0,2,6;t=bike,safety;f=weekly;l=7;n=yes". This script, run with
every Urbanist Watch update, finds confirmed subscribers with that field filled in,
ticks the matching Mailchimp group boxes (so personalised emails and the
"update your preferences" page work), tags them "Urbanist Watch", and clears the field.
It only touches contacts who signed up through the Urbanist Watch form.
"""
import os
import sys
from datetime import date

from digest import SITE, Mailchimp, PREFS, pvz

FIELD = "UWPREFS"
WELCOME_TAG = "Urbanist Watch welcome pending"


def welcome_html(sample: dict | None = None) -> str:
    """Welcome email listing the subscriber's choices. With sample=None the lists are
    Mailchimp conditional tags (each person sees their own); with a sample dict they're
    filled in, for previewing."""
    def pick(category, names, chosen=None):
        if sample is not None:
            return "".join(f"<li>{n}</li>" for n in names if n in chosen)
        return "".join(f"*|INTERESTED:{category}:{n}|*<li>{n}</li>*|END:INTERESTED|*" for n in names)

    ul = f'style="margin:4px 0 16px;padding-left:22px;font-family:{pvz.FONT};font-size:16px;line-height:1.55;color:{pvz.TEXT}"'
    h3 = f'style="margin:14px 0 2px;font-family:{pvz.FONT};font-size:17px;font-weight:700;color:{pvz.INK}"'
    sp = sample or {}
    nc = (f"<li>{sp['nc']} (your neighborhood council)</li>" if sp.get("nc") else "") if sample is not None else \
        f"*|IF:{PREFS['nc_merge_field']}|*<li>*|{PREFS['nc_merge_field']}|* (your neighborhood council)</li>*|END:IF|*"
    body = (
        pvz.title_box("You're in!") +
        f'<p style="{pvz.P}">Thanks for joining <b style="color:{pvz.INK}">Urbanist Watch</b> from People\'s Vision Zero. '
        f'We\'ll email you when public meetings about street safety, bike lanes, transit, parking and housing are coming up '
        f'— so you can show up and speak up. Here\'s what you signed up for:</p>' +
        pvz.callout(f"How often: {pick(PREFS['frequency_category'], list(PREFS['frequency'].values()), {sp.get('freq')})}"
                    .replace("<li>", "").replace("</li>", "")) +
        f'<div {h3}>Places</div><ul {ul}>{pick(PREFS["areas_category"], list(PREFS["areas"]), set(sp.get("areas", [])))}{nc}</ul>' +
        f'<div {h3}>Topics</div><ul {ul}>{pick(PREFS["topics_category"], list(PREFS["topics"].values()), set(sp.get("topics", [])))}</ul>' +
        f'<div {h3}>Looking ahead</div><ul {ul}>{pick(PREFS["lookahead_category"], list(PREFS["lookahead"].values()), {sp.get("look")})}</ul>' +
        f'<div {h3}>People\'s Vision Zero newsletter</div><ul {ul}>'
        + (("<li>Yes — about once a month</li>" if sp.get("news") == "Yes" else "<li>No thanks</li>") if sample is not None else
           f"*|INTERESTED:{PREFS['newsletter_category']}:Yes|*<li>Yes — about once a month</li>*|END:INTERESTED|*"
           f"*|INTERESTED:{PREFS['newsletter_category']}:No|*<li>No thanks</li>*|END:INTERESTED|*") + "</ul>" +
        pvz.button("Change my preferences", "*|UPDATE_PROFILE|*") +
        f'<p style="{pvz.P}">Want meetings in your calendar too? On the <a href="{SITE}" style="{pvz.A}">Urbanist Watch page</a>, '
        f'pick your places and tap <b style="color:{pvz.INK}">Add to my calendar</b> — it updates by itself.</p>'
    )
    return pvz.page(body, preheader="Here's what you signed up for — and how to change it anytime.",
                    footer_note="You signed up for Urbanist Watch on peoplesvisionzero.org.<br>")


def send_welcome(mc, list_id, member_ids):
    """One small campaign to everyone synced this run; each sees their own choices."""
    if not member_ids:
        return
    segs = mc("GET", f"/lists/{list_id}/segments", params={"type": "static", "count": 1000})["segments"]
    seg = next((x for x in segs if x["name"] == WELCOME_TAG), None)
    if not seg:
        print("Welcome tag not found; skipping welcome email."); return
    camp = mc("POST", "/campaigns", json={
        "type": "regular",
        "recipients": {"list_id": list_id, "segment_opts": {"saved_segment_id": seg["id"]}},
        "settings": {"subject_line": "Welcome to Urbanist Watch — here's what you signed up for",
                     "preview_text": "Your places, topics and how often — change them anytime.",
                     "title": f"Urbanist Watch welcome {date.today().isoformat()}",
                     "from_name": "Peoples Vision Zero", "reply_to": "contact@peoplesvisionzero.org"},
    })
    mc("PUT", f"/campaigns/{camp['id']}/content", json={"html": welcome_html()})
    mc("POST", f"/campaigns/{camp['id']}/actions/send")
    for mid in member_ids:  # take them off the "pending" tag so they never get it twice
        mc("POST", f"/lists/{list_id}/members/{mid}/tags", json={"tags": [{"name": WELCOME_TAG, "status": "inactive"}]})
    print(f"Sent welcome email to {len(member_ids)} new subscriber(s).")


def parse(code: str) -> dict:
    out = {}
    for part in code.split(";"):
        k, _, v = part.partition("=")
        out[k.strip()] = v.strip()
    return out


def main():
    key = os.environ.get("MAILCHIMP_API_KEY")
    if not key:
        print("No MAILCHIMP_API_KEY; skipping sign-up sync.")
        return
    mc = Mailchimp(key)
    list_id = os.environ.get("MAILCHIMP_LIST_ID") or mc("GET", "/lists", params={"count": 1})["lists"][0]["id"]

    # name -> interest id, per category
    ids = {}
    for c in mc("GET", f"/lists/{list_id}/interest-categories", params={"count": 60})["categories"]:
        ints = mc("GET", f"/lists/{list_id}/interest-categories/{c['id']}/interests", params={"count": 60})["interests"]
        ids[c["title"]] = {i["name"]: i["id"] for i in ints}

    area_names = list(PREFS["areas"])
    done = offset = 0
    synced = []
    while True:
        page = mc("GET", f"/lists/{list_id}/members", params={
            "status": "subscribed", "count": 500, "offset": offset,
            "fields": "members.id,members.merge_fields,total_items"})
        for m in page["members"]:
            code = (m.get("merge_fields") or {}).get(FIELD) or ""
            if not code.strip():
                continue
            p = parse(code)
            areas = {area_names[int(i)] for i in p.get("a", "").split(",") if i.isdigit() and int(i) < len(area_names)}
            topics = {PREFS["topics"][t] for t in p.get("t", "").split(",") if t in PREFS["topics"]}
            freq = PREFS["frequency"].get(p.get("f"), PREFS["frequency"]["weekly"])
            look = PREFS["lookahead"].get(p.get("l"), PREFS["lookahead"]["7"])
            news = PREFS["newsletter"].get(p.get("n"), PREFS["newsletter"]["yes"])
            want = {
                PREFS["areas_category"]: areas, PREFS["topics_category"]: topics,
                PREFS["frequency_category"]: {freq}, PREFS["lookahead_category"]: {look},
                PREFS["newsletter_category"]: {news},
            }
            interests = {iid: (name in want[cat]) for cat, opts in ids.items() if cat in want for name, iid in opts.items()}
            mc("PATCH", f"/lists/{list_id}/members/{m['id']}",
               json={"interests": interests, "merge_fields": {FIELD: ""}})
            mc("POST", f"/lists/{list_id}/members/{m['id']}/tags",
               json={"tags": [{"name": PREFS["subscriber_tag"], "status": "active"},
                              {"name": WELCOME_TAG, "status": "active"}]})
            synced.append(m["id"])
            done += 1
        offset += 500
        if offset >= page["total_items"]:
            break
    print(f"Synced preferences for {done} new Urbanist Watch subscriber(s).")
    send_welcome(mc, list_id, synced)


if __name__ == "__main__":
    if "--preview" in sys.argv:
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "welcome-preview.html")
        open(out, "w", encoding="utf-8").write(welcome_html({
            "areas": ["Westside NCs", "Countywide (Metro & LA County)"], "nc": "Palms NC",
            "topics": ["Bike lanes and cycling", "Street safety and redesign"], "freq": "Weekly",
            "look": "Next 7 days", "news": "Yes"}))
        print("Wrote data/welcome-preview.html")
    else:
        main()
