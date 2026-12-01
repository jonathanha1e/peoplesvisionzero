"""Upload a PVZ campaign (email/campaigns/*.md) to Mailchimp as a DRAFT.

Recipients: the whole audience except people who chose "No" for the
Peoples Vision Zero newsletter (so Urbanist-Watch-only subscribers are skipped).
Never sends; you review and send it in Mailchimp.

    MAILCHIMP_API_KEY=... python make_draft.py campaigns/2026-12-06-sunset.md
(Runs in GitHub Actions: "PVZ email draft" workflow.)
"""
import os
import sys
from pathlib import Path

import requests

import pvz_email

NEWSLETTER_CATEGORY = "Peoples Vision Zero newsletter"


def main():
    src = Path(sys.argv[1])
    meta, body = pvz_email.markdown_to_email(src.read_text(encoding="utf-8"))
    html = pvz_email.page(body, preheader=meta.get("preheader", ""), hero=meta.get("hero") or None)
    key = os.environ["MAILCHIMP_API_KEY"]
    base = f"https://{key.split('-')[-1]}.api.mailchimp.com/3.0"
    s = requests.Session(); s.auth = ("pvz", key)

    def mc(method, path, **kw):
        r = s.request(method, base + path, timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Mailchimp {method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.text else {}

    list_id = os.environ.get("MAILCHIMP_LIST_ID") or mc("GET", "/lists", params={"count": 1})["lists"][0]["id"]
    recipients = {"list_id": list_id}
    cats = mc("GET", f"/lists/{list_id}/interest-categories", params={"count": 60})["categories"]
    cat = next((c for c in cats if c["title"] == NEWSLETTER_CATEGORY), None)
    if cat:
        no = next(i for i in mc("GET", f"/lists/{list_id}/interest-categories/{cat['id']}/interests")["interests"]
                  if i["name"] == "No")
        recipients["segment_opts"] = {"match": "all", "conditions": [
            {"condition_type": "Interests", "field": f"interests-{cat['id']}", "op": "interestnotcontains", "value": [no["id"]]}]}
    subject = meta.get("subject") or src.stem
    camp = mc("POST", "/campaigns", json={"type": "regular", "recipients": recipients, "settings": {
        "subject_line": subject, "preview_text": meta.get("preheader", ""), "title": f"PVZ: {subject}",
        "from_name": "Peoples Vision Zero", "reply_to": "contact@peoplesvisionzero.org"}})
    mc("PUT", f"/campaigns/{camp['id']}/content", json={"html": html})
    n = mc("GET", f"/campaigns/{camp['id']}", params={"fields": "recipients.recipient_count"})["recipients"].get("recipient_count")
    print(f"Created DRAFT '{subject}' (campaign {camp['id']}) for {n} recipients. Review and send it in Mailchimp.")


if __name__ == "__main__":
    main()
