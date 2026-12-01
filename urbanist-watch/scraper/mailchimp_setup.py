"""One-time Mailchimp setup for Urbanist Watch email preferences. Safe to re-run:
it adds what's missing, removes group options nobody has picked that we no longer offer,
and never deletes or edits contacts.

Creates in the audience:
  - group categories "Areas" (checkboxes), "Topics" (checkboxes), "Look-ahead" (radio)
    with the options in email_prefs.json
  - a text field MYNC ("My neighborhood council")
  - a tag "Urbanist Watch"

Runs in GitHub Actions with the MAILCHIMP_API_KEY secret (workflow "Urbanist Watch Mailchimp setup").
"""
import json
import os
import sys

from digest import Mailchimp, PREFS


def main():
    mc = Mailchimp(os.environ["MAILCHIMP_API_KEY"])
    lists = mc("GET", "/lists", params={"count": 50, "fields": "lists.id,lists.name,lists.stats.member_count"})["lists"]
    print("Audiences in this Mailchimp account:")
    for l in lists:
        print(f"  - {l['name']}  (id {l['id']}, {l['stats']['member_count']} contacts)")
    list_id = os.environ.get("MAILCHIMP_LIST_ID")
    if not list_id:
        if len(lists) != 1:
            print("More than one audience: set a repository variable MAILCHIMP_LIST_ID to the right id and re-run.")
            sys.exit(1)
        list_id = lists[0]["id"]
    print(f"\nUsing audience {list_id}\n")

    cats = mc("GET", f"/lists/{list_id}/interest-categories", params={"count": 60})["categories"]
    wanted = [
        (PREFS["areas_category"], "checkboxes", list(PREFS["areas"])),
        (PREFS["topics_category"], "checkboxes", list(PREFS["topics"].values())),
        (PREFS["lookahead_category"], "radio", list(PREFS["lookahead"].values())),
        (PREFS["frequency_category"], "radio", list(PREFS["frequency"].values())),
        (PREFS["newsletter_category"], "radio", list(PREFS["newsletter"].values())),
    ]
    for title, kind, options in wanted:
        cat = next((c for c in cats if c["title"] == title), None)
        if not cat:
            cat = mc("POST", f"/lists/{list_id}/interest-categories", json={"title": title, "type": kind})
            print(f"Created group category '{title}'")
        else:
            print(f"Group category '{title}' already exists")
        existing = mc("GET", f"/lists/{list_id}/interest-categories/{cat['id']}/interests", params={"count": 60})["interests"]
        have = {i["name"] for i in existing}
        for i in existing:  # retire options we no longer offer, but only if nobody has picked them
            if i["name"] not in options and str(i.get("subscriber_count", "0")) == "0":
                mc("DELETE", f"/lists/{list_id}/interest-categories/{cat['id']}/interests/{i['id']}")
                print(f"   - removed unused option {i['name']}")
        for i, name in enumerate(options):
            if name not in have:
                mc("POST", f"/lists/{list_id}/interest-categories/{cat['id']}/interests",
                   json={"name": name, "display_order": i})
                print(f"   + {name}")

    fields = mc("GET", f"/lists/{list_id}/merge-fields", params={"count": 100})["merge_fields"]
    tag = PREFS["nc_merge_field"]
    if not any(f["tag"] == tag for f in fields):
        mc("POST", f"/lists/{list_id}/merge-fields",
           json={"tag": tag, "name": "My neighborhood council", "type": "text", "public": True, "required": False})
        print(f"Created field {tag}")
    else:
        print(f"Field {tag} already exists")

    if not any(f["tag"] == "UWPREFS" for f in fields):
        mc("POST", f"/lists/{list_id}/merge-fields",
           json={"tag": "UWPREFS", "name": "Urbanist Watch signup choices", "type": "text", "public": False, "required": False})
        print("Created hidden field UWPREFS")
    else:
        print("Field UWPREFS already exists")

    segs = mc("GET", f"/lists/{list_id}/segments", params={"type": "static", "count": 1000})["segments"]
    if not any(s["name"] == PREFS["subscriber_tag"] for s in segs):
        mc("POST", f"/lists/{list_id}/segments", json={"name": PREFS["subscriber_tag"], "static_segment": []})
        print(f"Created tag '{PREFS['subscriber_tag']}'")
    else:
        print(f"Tag '{PREFS['subscriber_tag']}' already exists")
    info = mc("GET", f"/lists/{list_id}", params={"fields": "subscribe_url_long"})
    print(f"\nPublic sign-up page: {info.get('subscribe_url_long')}")
    print("\nDone.")


if __name__ == "__main__":
    main()
