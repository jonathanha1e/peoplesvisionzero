"""Makes FAKE data for previewing the page design: data/demo.json.

Open the page with ?demo (e.g. http://localhost:8766/urbanist-watch/?demo) to load it.
Nothing here is real. data/demo.json is git-ignored so it never gets published.
"""
import json
import os
import random
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
random.seed(7)

cfg = json.load(open(os.path.join(HERE, "sources.json")))
topics = {k: v["label"] for k, v in json.load(open(os.path.join(HERE, "topics.json"))).items() if not k.startswith("_")}

# (topic, matched terms, fake agenda text)
ITEMS = [
    ("bike", ["protected bike lane"], "DEMO: Motion to install a parking-protected bike lane on Elm Avenue between 3rd St and Harbor Blvd, including concrete curb separation at intersections."),
    ("bike", ["bike lanes", "road diet"], "DEMO: Presentation from DOT on the Maple Street road diet, converting two travel lanes to buffered bike lanes and a center turn lane."),
    ("bike", ["bike share"], "DEMO: Report on expanding the bike share network with 40 new docking stations near transit stops."),
    ("bike", ["bikeway", "class iv bikeway"], "DEMO: Approve design contract for the Riverside Class IV bikeway gap closure, connecting two existing segments of the river path."),
    ("safety", ["speed humps"], "DEMO: Community request for speed humps on Oak Lane after repeated speeding complaints near the elementary school."),
    ("safety", ["traffic circle", "traffic calming"], "DEMO: Discussion of a neighborhood traffic calming plan, including a pilot traffic circle at 5th & Pine."),
    ("safety", ["curb extensions", "crosswalk"], "DEMO: Letter of support for curb extensions and a high-visibility crosswalk at the Main Street library entrance."),
    ("safety", ["vision zero", "leading pedestrian interval"], "DEMO: Vision Zero quarterly update; staff recommend leading pedestrian intervals at 25 high-injury intersections."),
    ("safety", ["roundabout"], "DEMO: Consider replacing the four-way stop at Canyon Rd & Vista Dr with a single-lane roundabout."),
    ("transit", ["bus lane", "bus priority"], "DEMO: Approve 24/7 bus-only lanes on Central Avenue as part of the bus priority corridor program."),
    ("transit", ["bus stop", "bus shelter"], "DEMO: Install 12 new bus shelters with shade and real-time arrival signs along the Line 999 route."),
    ("transit", ["light rail", "transit station"], "DEMO: Update on station-area planning for the future light rail extension, with a community workshop schedule."),
    ("parking", ["parking minimums"], "DEMO: Ordinance to eliminate parking minimums for new housing within half a mile of major transit."),
    ("parking", ["removal of parking", "parking spaces"], "DEMO: Removal of 14 on-street parking spaces to accommodate a new loading zone and bike corral."),
    ("parking", ["parking meters"], "DEMO: Proposal to extend parking meter hours and reinvest revenue in sidewalk repair."),
    ("housing", ["transit oriented development", "affordable housing"], "DEMO: Hearing on a 220-unit transit-oriented development with 40 affordable homes and no on-site parking."),
    ("housing", ["density bonus"], "DEMO: Density bonus application for a mixed-use building with ground-floor retail on Broadway."),
    ("housing", ["rezoning", "housing element"], "DEMO: Housing Element rezoning program to allow apartments along commercial corridors."),
    ("publicspace", ["parklet", "outdoor dining"], "DEMO: Make the outdoor dining parklet program permanent and simplify the permit process for small restaurants."),
    ("publicspace", ["open streets"], "DEMO: Funding request for a spring open streets event closing 3 miles of road to cars for a day."),
    ("publicspace", ["pedestrian plaza"], "DEMO: Convert the slip lane at Sunset & 2nd into a pedestrian plaza with seating and trees."),
]
BODIES = ["City Council", "Planning Commission", "Transportation Committee", "Board Meeting", "Land Use Committee",
          "Public Works Committee", "Mobility & Sustainability Committee", "Special Board Meeting"]
LOCS = ["City Hall, Council Chambers", "Community Center, Room B", "Public Library Meeting Room", ""]

today = date.today()
meetings = []
nc = json.load(open(os.path.join(HERE, "nc_councils.json")))
nc_names = list(nc.values())


def online():
    if random.random() < 0.45:
        return None
    mid = "".join(random.choice("0123456789") for _ in range(11))
    return {"url": f"https://us02web.zoom.us/j/{mid}", "service": "Zoom",
            "meeting_id": f"{mid[:3]} {mid[3:7]} {mid[7:]}", "passcode": str(random.randint(100000, 999999))}


def add(agency, region, subregion, body, day, pending=False):
    h = random.choice([9, 10, 13, 17, 18, 18, 19])
    picks = random.sample(ITEMS, random.choice([1, 1, 2, 2, 3, 4, 6]))
    items = [] if pending else [{"title": None, "topics": [t], "terms": terms, "snippet": text,
                                 "url": "https://example.com/demo-item"} for t, terms, text in picks]
    meetings.append({
        "id": f"demo-{len(meetings)}", "agency": agency, "body": body, "region": region, "subregion": subregion,
        "start": f"{(today + timedelta(days=day)).isoformat()}T{h:02d}:{random.choice(['00', '30'])}:00",
        "location": random.choice(LOCS), "url": "https://example.com/demo-agenda", "agenda_url": None,
        "has_agenda": not pending, "pending": pending, "items": items, "online": online(),
        "topics": sorted({i["topics"][0] for i in items}),
        "first_seen": (datetime.now(timezone.utc) - timedelta(days=random.choice([0, 1, 5, 9]))).isoformat(timespec="seconds"),
    })


for s in cfg["sources"]:
    if s["platform"] == "nc_inbox" or s.get("enabled") is False:
        continue
    big = s["region"] in ("Countywide",)
    for _ in range(random.randint(2, 4) if big else random.choice([0, 1, 1, 2])):
        add(s["name"], s["region"], s["subregion"], random.choice(BODIES), random.randint(-25, 50))
    if big or random.random() < 0.2:
        add(s["name"], s["region"], s["subregion"], "City Council", random.randint(20, 60), pending=True)

for c in random.sample(nc_names, 30):
    add(c["name"], "City of Los Angeles", c["subregion"], random.choice(BODIES[2:]), random.randint(-20, 45))

# a few on the same day, so the calendar shows "+ more"
for c in random.sample(nc_names, 5):
    add(c["name"], "City of Los Angeles", c["subregion"], "Land Use Committee", 4)

meetings.sort(key=lambda m: m["start"])
out = {
    "demo": True,
    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "regions": cfg["regions"], "region_ncs": cfg.get("region_ncs", {}), "topics": topics,
    "sources": [{"name": s["name"], "region": s["region"], "subregion": s["subregion"],
                 "ok": None if s.get("enabled") is False else True, "note": s.get("_note", "")} for s in cfg["sources"]],
    "meetings": meetings,
}
path = os.path.join(HERE, "..", "data", "demo.json")
json.dump(out, open(path, "w"), indent=1)
print(f"Wrote {len(meetings)} fake meetings to data/demo.json")
