"""Turn website sign-ups into Mailchimp preferences.

The website's sign-up form stores the visitor's choices in a hidden text field
(UWPREFS), e.g.  "a=0,2,6;t=bike,safety;f=weekly;l=7;n=yes". This script, run with
every Urbanist Watch update, finds confirmed subscribers with that field filled in,
ticks the matching Mailchimp group boxes (so personalised emails and the
"update your preferences" page work), tags them "Urbanist Watch", and clears the field.
It only touches contacts who signed up through the Urbanist Watch form.
"""
import os

from digest import Mailchimp, PREFS

FIELD = "UWPREFS"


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
               json={"tags": [{"name": PREFS["subscriber_tag"], "status": "active"}]})
            done += 1
        offset += 500
        if offset >= page["total_items"]:
            break
    print(f"Synced preferences for {done} new Urbanist Watch subscriber(s).")


if __name__ == "__main__":
    main()
