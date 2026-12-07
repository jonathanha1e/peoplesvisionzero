"""LA Neighborhood Councils + City boards/commissions, via the city's agenda emails.

LA has no working public feed of Neighborhood Council agendas (checked Dec
2026: the lacity.gov NC calendar API returns zero events and the old ENS
website is offline). What does work is the ENS *email* service: subscribe
a dedicated inbox to all 99 councils and it receives a link to each new
agenda PDF. This module reads that inbox.

It only runs when NC_IMAP_USERNAME and NC_IMAP_APP_PASSWORD are set
(GitHub Actions secrets). Because each email only arrives once, results
are saved to data/nc_meetings.json and carried between runs.
"""
import email
import html
import imaplib
import json
import os
import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from fetch import get, html_links, pdf_links, pdf_to_text
from online import find_in_person, find_online
from tagger import split_blocks, tag_blocks

HERE = os.path.dirname(__file__)
with open(os.path.join(HERE, "nc_councils.json"), encoding="utf-8") as f:
    COUNCILS = json.load(f)  # {"ensnc_823": {"name": "Arleta NC", "subregion": "San Fernando Valley"}}
with open(os.path.join(HERE, "city_boards.json"), encoding="utf-8") as f:
    BOARDS = json.load(f)    # {"ensbc_123": {"name": "City Planning Commission", "subregion": "Citywide", "board": true}}
_BY_LEN = sorted(list(COUNCILS.values()) + list(BOARDS.values()), key=lambda c: len(c["name"]), reverse=True)
_SKIP_SUBJECT = re.compile(r"subscri|confirm|welcome|verify", re.I)
URL_RE = re.compile(r"https?://[^\s\"'<>]+")

PDF_LINK_RE = re.compile(r"https?://[^\s\"'<>]+\.pdf", re.I)
MONTH_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|"
                      r"November|December)\s+(\d{1,2}),?\s+(\d{4})\b", re.I)
NUM_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})\s*([AP])\.?M\.?", re.I)


# Other agencies we get by email (cities without a public agenda feed). Each "inbox" source in
# sources.json lists "inbox_match": words found in the sender address or subject of its emails,
# and "confirm_hosts": the only hosts whose subscription-confirm links we will follow.
with open(os.path.join(HERE, "sources.json"), encoding="utf-8") as f:
    INBOX_SOURCES = [s for s in json.load(f)["sources"] if s["platform"] == "inbox" and s.get("inbox_match")]
CONFIRM_HOSTS = {"ens2.lacity.org", "lms.lacity.gov"} | {h.lower() for s in INBOX_SOURCES for h in s.get("confirm_hosts", [])}


def _inbox_source(sender: str, subject: str) -> dict | None:
    hay = f"{sender} {subject}".lower()
    # Longest match wins, so "City of Bell Gardens" isn't filed under "City of Bell".
    hits = [(len(w), s) for s in INBOX_SOURCES for w in s["inbox_match"] if w.lower() in hay]
    return max(hits, key=lambda h: h[0])[1] if hits else None


def enabled() -> bool:
    return bool(os.environ.get("NC_IMAP_USERNAME") and os.environ.get("NC_IMAP_APP_PASSWORD"))


def _council(text: str) -> dict | None:
    """Which council/board an email or agenda is from: by ENS list id if present, else by name."""
    for list_id in re.findall(r"ens(?:nc|bc)_\d+", text, re.I):
        c = COUNCILS.get(list_id.lower()) or BOARDS.get(list_id.lower())
        if c:
            return c
    low = " ".join(text.lower().split())
    for c in _BY_LEN:
        core = re.sub(r"\b(nc|neighborhood councils?|council)\b", "", c["name"], flags=re.I).strip().lower()
        if c["name"].lower() in low or (len(core) > 4 and core in low) or any(x.lower() in low for x in c.get("aliases", [])):
            return c
    return None


def _meeting_start(text: str, fallback: str | None) -> str | None:
    head = text[:1200]
    d = None
    for m in sorted(filter(None, [MONTH_RE.search(head), NUM_RE.search(head)]), key=lambda m: m.start()):
        try:
            if m.re is MONTH_RE:
                d = datetime.strptime(" ".join(m.groups()), "%B %d %Y").date()
            else:
                d = datetime.strptime("/".join(m.groups()), "%m/%d/%Y").date()
            break
        except ValueError:
            continue
    if not d:
        return fallback
    t = TIME_RE.search(head)
    if t:
        h = int(t.group(1)) % 12 + (12 if t.group(3).upper() == "P" else 0)
        return f"{d.isoformat()}T{h:02d}:{t.group(2)}:00"
    return d.isoformat()


# ENS subjects start with the exact meeting time: "12/02/2026 06:30 PM - Greater Wilshire NC ..."
_SUBJECT_WHEN = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})\s*([AP])M\b", re.I)
_CANCELLED = re.compile(r"\bcancel+ed\b|\bcancellation\b", re.I)


# City Clerk (lms.lacity.gov) emails for the City Council and its committees.
_LA_COUNCIL = re.compile(r"\b(City Council|(?:Ad Hoc )?[A-Z][\w,&'-]*\s+(?:(?:[A-Z][\w,&'-]*|and|of|the|for)\s+){0,9}Committee(?: on [\w ,&'-]+)?)\b")


def _la_council_body(subject: str, text: str) -> dict | None:
    m = _LA_COUNCIL.search(subject) or _LA_COUNCIL.search(text[:600])
    if not m:
        return None
    name = " ".join(m[1].split()).removeprefix("Agenda ").removeprefix("Revised ").strip()
    return {"name": name, "subregion": "Citywide", "board": True}


def _subject_start(subject: str) -> str | None:
    m = _SUBJECT_WHEN.search(subject)
    if not m:
        return None
    mo, dy, yr, hh, mi, ap = m.groups()
    h = int(hh) % 12 + (12 if ap.upper() == "P" else 0)
    try:
        return datetime(int(yr), int(mo), int(dy), h, int(mi)).isoformat()
    except ValueError:
        return None


CLERK_PDF = "https://d22tgksh1zpp6f.cloudfront.net/OnlineDocs/agendas/{year}/{slug}-v{n}.pdf"


def _clerk_pdf(page: str | None) -> tuple[str, bytes] | None:
    """The latest agenda PDF for a City Clerk meeting, or None.

    The Clerk's emails link to lms.lacity.gov/meetings/<slug>. That site blocks robots, but the
    agenda PDFs themselves are public files on the Clerk's CloudFront file server, at
    .../agendas/<year>/<slug>-v<n>.pdf (v1 = first agenda, v2 = first revision ...).
    Missing versions return 403, so step up from v1 and keep the last one that exists.
    """
    import requests
    m = re.search(r"lms\.lacity\.gov/meetings/((\d{4})-\d\d-\d\d-[\w-]+)", page or "")
    if not m:
        return None
    best = None
    for n in range(1, 15):
        url = CLERK_PDF.format(year=m[2], slug=m[1], n=n)
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "UrbanistWatch/1.0 (+https://peoplesvisionzero.org)"})
        except requests.RequestException:
            break
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            break
        best = (url, r.content)
    return best


def _clerk_start(subject: str, text: str) -> str | None:
    """City Clerk subjects: "New regular agenda: City Council meeting on December 9, 2026"."""
    m = MONTH_RE.search(subject)
    if not m:
        return None
    try:
        d = datetime.strptime(" ".join(m.groups()), "%B %d %Y").date()
    except ValueError:
        return None
    t = TIME_RE.search(text[:3000])
    if t:
        h = int(t.group(1)) % 12 + (12 if t.group(3).upper() == "P" else 0)
        return f"{d.isoformat()}T{h:02d}:{t.group(2)}:00"
    return d.isoformat()


def _title(text: str, subject: str) -> str:
    lines = [l.strip() for l in text.splitlines()[:40] if 4 < len(l.strip()) < 120]
    for pat in (r"meeting|agenda|town hall", r"committee|board"):
        for line in lines:
            if re.search(pat, line, re.I) and not re.search(r"@|www\.|president|secretary", line, re.I):
                return line
    return subject.strip() or "Meeting"


def _confirm_subscription(msg) -> None:
    """If the city asks us to confirm a subscription, follow its confirm link.
    Only links on the city's own sign-up host are ever opened."""
    for part in msg.walk():
        payload = part.get_payload(decode=True)
        if not payload or part.get_content_type() not in ("text/plain", "text/html"):
            continue
        txt = html.unescape(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
        for link in URL_RE.findall(txt):
            if (urlparse(link).hostname or "").lower() in CONFIRM_HOSTS and re.search(r"confirm|verify|activate|optin|opt-in", link, re.I):
                try:
                    get(link)
                    print(f"   confirmed subscription: {link[:80]}")
                except Exception as e:
                    print(f"   ! couldn't confirm ({e})")


def collect(data_dir: str) -> list[dict]:
    """Reads new ENS emails, returns ALL stored NC meetings (old + new)."""
    store_path = os.path.join(data_dir, "nc_meetings.json")
    seen_path = os.path.join(data_dir, "nc_seen_uids.json")
    stored = json.load(open(store_path)) if os.path.exists(store_path) else []
    seen = set(json.load(open(seen_path))) if os.path.exists(seen_path) else set()

    conn = imaplib.IMAP4_SSL(os.environ.get("NC_IMAP_HOST", "imap.gmail.com"), 993)
    # Strip spaces: Google shows app passwords as "abcd efgh ijkl mnop".
    conn.login(os.environ["NC_IMAP_USERNAME"].strip(), "".join(os.environ["NC_IMAP_APP_PASSWORD"].split()))
    # LA City mail: ENS (NCs, boards) from lacity.org; City Clerk (Council, committees) from
    # subscriptions.clerk.lacity.gov.
    senders = [x.strip().lower() for x in os.environ.get("NC_SENDER_FILTER", "lacity.org,lacity.gov").split(",") if x.strip()]
    by_id = {m["id"]: m for m in stored}
    heard_path = os.path.join(data_dir, "nc_last_heard.json")  # sender name -> date of its latest agenda email
    heard = json.load(open(heard_path)) if os.path.exists(heard_path) else {}

    # One-time: Clerk emails that arrived before we accepted lacity.gov were marked seen and
    # dropped. Forget them so they're read again.
    if "migrated:clerk-v4" not in seen:  # v4: re-read them to fetch their agenda PDFs
        by_id = {k: m for k, m in by_id.items() if "lms.lacity.gov/meetings/" not in (m.get("url") or "")}
        for folder, prefix in (("INBOX", ""), ('"[Gmail]/Spam"', "spam:")):
            if conn.select(folder, readonly=True)[0] == "OK":
                _, d = conn.uid("search", None, '(FROM "clerk.lacity.gov")')
                seen -= {prefix + x.decode() for x in d[0].split()}
        seen.add("migrated:clerk-v3")
        seen.add("migrated:clerk-v4")

    # Read the inbox AND spam: city bulk mail often lands in Gmail's spam folder.
    # Seen-keys are "<uid>" for the inbox (as before) and "spam:<uid>" for spam.
    new_msgs = []
    for folder, prefix in (("INBOX", ""), ('"[Gmail]/Spam"', "spam:")):
        status, _ = conn.select(folder, readonly=bool(prefix))
        if status != "OK":
            continue
        _, data = conn.uid("search", None, "ALL")
        for uid in data[0].split():
            key = prefix + uid.decode()
            if key in seen:
                continue
            _, msg_data = conn.uid("fetch", uid, "(RFC822)")
            seen.add(key)
            if msg_data and msg_data[0]:
                new_msgs.append((key, msg_data[0][1]))

    for u, raw in new_msgs:
        msg = email.message_from_bytes(raw)
        subject = " ".join(str(msg.get("Subject") or "").split())
        domain = (re.search(r"@([\w.-]+)", msg.get("From") or "") or [None, "?"])[1].lower()
        other = None
        from_ = (msg.get("From") or "").lower()
        clerk = "clerk.lacity.gov" in from_
        if not any(x in from_ for x in senders):
            other = _inbox_source(msg.get("From") or "", subject)
            if not other:
                print(f"   - ignored (from {domain}): {subject[:80]}")
                continue
        _confirm_subscription(msg)  # no-op unless it's a city "please confirm" email
        try:
            received = parsedate_to_datetime(msg.get("Date")).date().isoformat()
        except Exception:
            received = date.today().isoformat()

        pdfs, body_text = [], ""
        for part in msg.walk():
            fn = part.get_filename() or ""
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            if fn.lower().endswith(".pdf"):
                pdfs.append((None, payload))
            elif part.get_content_type() in ("text/plain", "text/html"):
                txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                body_text += txt
                pdfs += [(link, None) for link in dict.fromkeys(PDF_LINK_RE.findall(txt))]

        if _CANCELLED.search(subject):
            print(f"   - cancelled, skipped: {subject[:80]}")
            continue
        # The same agenda often comes both attached and linked: keep the link (it gives us a URL).
        if any(link for link, _ in pdfs):
            pdfs = [(link, blob) for link, blob in pdfs if link]
        if not pdfs and _SKIP_SUBJECT.search(subject):
            print(f"   - subscription notice: {subject[:80]}")
            continue  # a subscription/confirmation notice, not an agenda
        council = ({"name": other["name"], "subregion": other["subregion"], "region": other["region"], "source": other["id"]}
                   if other else _council(subject + " " + body_text[:2000]))
        if not pdfs and body_text.strip():
            # Some lists email a link to a web page (or the agenda itself) instead of a PDF.
            from fetch import html_to_text
            plain = html_to_text(body_text)
            links = [x for x in URL_RE.findall(body_text) if "unsubscribe" not in x.lower()]
            pdfs = [("__body__", plain.encode("utf-8"), links[0] if links else None)]
        else:
            pdfs = [(link, blob, link) for link, blob in pdfs]
        for link, blob, page in pdfs:
            clerk_pdf = None
            try:
                if link == "__body__" and clerk and (clerk_pdf := _clerk_pdf(page)):
                    text, links = pdf_to_text(clerk_pdf[1]), pdf_links(clerk_pdf[1]) + html_links(body_text)
                elif link == "__body__":
                    text, links = blob.decode("utf-8"), html_links(body_text)
                else:
                    data = blob if blob is not None else get(link).content
                    text, links = pdf_to_text(data), pdf_links(data) + html_links(body_text)
            except Exception as e:
                print(f"   ! NC PDF failed ({link}): {e}")
                if not clerk:
                    continue
                # The Clerk's agenda site blocks robots: still list the meeting, from the email.
                from fetch import html_to_text
                text, links = html_to_text(body_text), html_links(body_text)
            # Email didn't say who it's from? Look in the agenda's header; else label it a generic NC.
            if clerk or (not council and "lms.lacity.gov" in (msg.get("From") or "") + body_text):
                council = _la_council_body(subject, text) or council
            council = council or _council(text[:2500]) or {
                "name": re.sub(r"(?i)^(ens|fw|fwd)\s*:\s*", "", subject).strip()[:80] or "Neighborhood Council",
                "subregion": "Citywide"}
            key = page if link != "__body__" or clerk else None  # Clerk: new + revised agenda = one meeting
            mid = (council.get("source") or "nc") + "-" + re.sub(r"\W+", "", (key or f"{u}-{len(text)}"))[-40:]
            by_id[mid] = {
                "id": mid,
                "agency": council["name"] if council.get("source") else "City of Los Angeles" if council.get("board") else council["name"],
                "body": _title(text, subject) if council.get("source") or not council.get("board") else council["name"],
                "region": council.get("region", "City of Los Angeles"),
                "subregion": council["subregion"],
                "start": _subject_start(subject) or (_clerk_start(subject, html.unescape(re.sub(r"<[^>]+>", " ", body_text))) if clerk else None)
                         or _meeting_start(text, received),
                "location": find_in_person(text),
                "online": find_online(text[:15000], links),
                "url": page or "https://lacity.gov/government/subscribe-agendas",
                "agenda_url": page,
                "has_agenda": True,
                "items": tag_blocks(split_blocks(text)),
            }
            if clerk:
                by_id[mid]["location"] = by_id[mid]["location"] or "John Ferraro Council Chamber, City Hall, 200 N. Spring St., Los Angeles"
                if clerk_pdf:
                    by_id[mid]["agenda_url"] = clerk_pdf[0]
                else:
                    # No agenda PDF found: still list the Council/committee meeting, with the link.
                    by_id[mid].update(always=True, items=[],
                                      note="The agenda is on the City Clerk's site. Open it to see what's on it.")
            heard[council["name"]] = max(heard.get(council["name"], ""), received)
            print(f"   - agenda: {council['name']} | {by_id[mid]['start']} | "
                  f"{len(by_id[mid]['items'])} flagged items | {subject[:60]}")
    conn.logout()

    out = sorted(by_id.values(), key=lambda m: m["start"] or "")
    json.dump(out, open(store_path, "w"), indent=1)
    json.dump(sorted(seen), open(seen_path, "w"))
    json.dump(dict(sorted(heard.items())), open(heard_path, "w"), indent=1)
    return out
