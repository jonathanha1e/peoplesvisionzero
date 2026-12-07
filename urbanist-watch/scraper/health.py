"""Print a short report of agencies whose agenda site failed in the last scan (empty if all OK).
The workflow turns a non-empty report into a GitHub issue, which emails the repo owner."""
import json
import os

data = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "meetings.json"), encoding="utf-8"))
bad = [s for s in data["sources"] if s.get("ok") is False]
if bad:
    print(f"{len(bad)} agenda source(s) failed in the scan at {data['generated_at']}:\n")
    for s in bad:
        print(f"- **{s['name']}** ({s.get('region', '')}): {s.get('note', '')[:200]}")
    print("\nOne failure can be a temporary outage. If the same agency fails for several days, its "
          "website probably changed: ask Claude to look at it. This issue closes itself once every source works.")


# Neighborhood Councils / City boards that haven't emailed an agenda in a long time: the inbox's
# subscription to them may have lapsed. (NCs meet at least monthly; some boards less often.)
import re
from datetime import date, timedelta

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
subs_path, heard_path = os.path.join(DATA, "subscriptions.json"), os.path.join(DATA, "nc_last_heard.json")
if os.path.exists(subs_path) and os.path.exists(heard_path):
    norm = lambda s: re.sub(r"\s+", " ", re.sub(r"\b(agendas?|agd)\b", "", s, flags=re.I)).strip().lower()
    heard = {norm(k): v for k, v in json.load(open(heard_path)).items()}
    quiet = []
    for sub in json.load(open(subs_path)).values():
        if re.search(r"minutes|notification", sub["name"], re.I):
            continue  # lists that rarely send anything
        last = heard.get(norm(sub["name"])) or sub["at"]
        limit = 35 if sub["kind"] == "nc" else 75
        if date.fromisoformat(last) < date.today() - timedelta(days=limit):
            quiet.append(f"- {sub['name']}: last agenda email {last if norm(sub['name']) in heard else 'never (subscribed ' + sub['at'] + ')'}")
    if quiet:
        print(f"\n{len(quiet)} LA council/board email list(s) have gone quiet. The inbox may need re-subscribing "
              "(ask Claude to run scraper/subscribe.py for these):\n")
        print("\n".join(quiet))
