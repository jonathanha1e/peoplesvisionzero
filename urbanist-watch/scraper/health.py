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
