"""Subscribe the Urbanist Watch inbox to LA City agenda emails (ENS).

The city's sign-up form only takes one list per submission, so this sends
one request per list, politely spaced out.

    python subscribe.py --name "First Last" --email inbox@gmail.com            # dry run: shows what it would do
    python subscribe.py --name "First Last" --email inbox@gmail.com --send     # actually subscribe

Which lists: every Neighborhood Council, plus the City boards/commissions
whose names match RELEVANT_BOARDS (planning, transportation, streets, housing...).
Use --all-boards to subscribe to all 133 board lists instead.
"""
import argparse
import html
import json
import os
import re
import time

import requests

FORMS = {
    "nc": "https://ens2.lacity.org/index2_ctn_lacitynewnc.cfm",
    "boards": "https://ens2.lacity.org/index2_ctn_lacitynewbc.cfm",
}
RELEVANT_BOARDS = re.compile(
    r"planning commission|transportation|bicycle|pedestrian|street|mobility|public works commissioners|"
    r"affordable housing|housing commission|united to house|cultural heritage|neighborhood commissioners|"
    r"traffic|community forest|recreation and parks commissioners|harbor commissioners|climate emergency",
    re.I,
)
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "..", "data", "subscriptions.json")
UA = {"User-Agent": "UrbanistWatch/1.0 (public agenda monitor; peoplesvisionzero.org)"}


def lists_on(form_url: str) -> list[tuple[str, str]]:
    page = requests.get(form_url, headers=UA, timeout=60).text
    out = []
    for raw in re.findall(r'<input type="radio" value="([^"]+)"\s*name="mlist"', page):
        value = html.unescape(raw)
        list_id, _, name = value.partition(":")
        if name.strip():
            out.append((value, name.strip()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--send", action="store_true", help="actually subscribe (default is a dry run)")
    ap.add_argument("--all-boards", action="store_true")
    ap.add_argument("--only", choices=["nc", "boards"])
    ap.add_argument("--limit", type=int, help="only do the first N (for testing)")
    args = ap.parse_args()

    done = json.load(open(LOG)) if os.path.exists(LOG) else {}
    plan = []
    for kind, url in FORMS.items():
        if args.only and kind != args.only:
            continue
        for value, name in lists_on(url):
            if kind == "boards" and not args.all_boards and not RELEVANT_BOARDS.search(name):
                continue
            plan.append((kind, url, value, name))

    todo = [p for p in plan if p[2] not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(plan)} lists selected, {len(plan) - len(todo)} already subscribed, {len(todo)} to go.")
    for kind, url, value, name in todo:
        if not args.send:
            print(f"  [dry run] {kind:6} {name}")
            continue
        r = requests.post(f"{url}?fuseaction=su", headers=UA, timeout=60, data={
            "subname": args.name, "subemail": args.email, "mlist": value,
            "subscribe.x": "10", "subscribe.y": "10", "subscribe": "subscribe",
        })
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))
        ok = r.ok and re.search(r"request to subscribe to .{1,200} has been submitted", text, re.I)
        print(f"  {'OK ' if ok else '?? '} {kind:6} {name}  (HTTP {r.status_code})")
        if ok:
            done[value] = {"name": name, "kind": kind, "at": time.strftime("%Y-%m-%d")}
            json.dump(done, open(LOG, "w"), indent=1)
        else:
            print("      response:", text[:600])
        time.sleep(2)


if __name__ == "__main__":
    main()
