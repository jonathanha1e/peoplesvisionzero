# Urbanist Watch

A page on peoplesvisionzero.org that lists upcoming public meetings across LA County where
bike lanes, street safety, transit, parking, housing, or public space are on the agenda.

- **Page:** `urbanist-watch/index.html` (served by GitHub Pages at
  `https://jonathanha1e.github.io/peoplesvisionzero/urbanist-watch/`)
- **Data:** `urbanist-watch/data/`, refreshed automatically twice a day by
  `.github/workflows/urbanist-watch.yml`
  - `meetings.json`: what the page shows
  - `urbanist-watch.ics`: calendar feed people can subscribe to
  - `feed.xml`: RSS feed (used for the weekly Mailchimp email)
- **Scraper:** `urbanist-watch/scraper/`

## What it checks

| Agency | How | Status |
|---|---|---|
| LA Metro (Board + committees) | Legistar API | ✅ |
| LA County Board of Supervisors | Legistar API | ✅ |
| Long Beach | PrimeGov API | ✅ |
| Culver City | Legistar API | ✅ |
| Redondo Beach, Manhattan Beach | Legistar API | ✅ |
| Pomona | Legistar API | ✅ |
| City of Los Angeles (Council + committees) | — | ⏸ moved to `lms.lacity.gov` in Nov 2026, which blocks automated access. The old feed's code is kept; set `"enabled": true` in `sources.json` if a public feed reappears. |
| LA Neighborhood Councils (99) | Email inbox (see below) | ⏸ needs a one-time setup |

Adding another city on Legistar or PrimeGov only takes one entry in `scraper/sources.json`.
Many LA County cities use other agenda systems (Granicus, CivicPlus, etc.). Each of those needs a small new reader.

## Changing what counts as "urbanist"

Edit `scraper/topics.json`. Each topic has a list of words and phrases. Add or remove phrases
in quotes. Capitalization doesn't matter. The `exclude` list removes false alarms
(for example, "Parking and Business Improvement Area" isn't about parking policy).

Keyword matching is a **triage filter**. It flags items worth a look, but people should still
read the agenda.

## Putting it on peoplesvisionzero.org

1. In WordPress, create a new page called **Urbanist Watch** (slug `urbanist-watch`).
2. Add an **HTML** block/widget containing:
   ```html
   <iframe src="https://jonathanha1e.github.io/peoplesvisionzero/urbanist-watch/"
           title="Urbanist Watch: upcoming LA County street safety meetings"
           style="width:100%;height:100vh;min-height:720px;border:0"></iframe>
   ```
   The page scrolls inside the frame, so the filter bar stays pinned at the top. Inside the
   frame it hides its own PVZ logo, since your site's header already shows it.
3. Add it to the menu next to **Corners**.

## Email subscriptions (Mailchimp, from contact@peoplesvisionzero.org)

**Sign-up box.** In Mailchimp: *Audience → Signup forms → Embedded forms*. In the code it shows,
find `action="https://....list-manage.com/subscribe/post?u=...&id=..."`. Copy that URL into
`MAILCHIMP_FORM_URL` near the top of the `<script>` in `index.html`. It isn't a secret.
Optionally, create a tag called "Urbanist Watch" and put its number in `MAILCHIMP_TAG_ID` so these
subscribers can be emailed separately from the main newsletter.

**Weekly email.** In Mailchimp: *Create → Email → Automated → Share blog updates* (RSS-to-email).
- RSS feed URL: `https://jonathanha1e.github.io/peoplesvisionzero/urbanist-watch/data/feed.xml`
- Send: weekly (for example, Sunday morning)
- Recipients: the "Urbanist Watch" tag (or the whole audience)
- From: contact@peoplesvisionzero.org

Mailchimp then sends the upcoming meetings each week on its own. It skips the email when nothing is new.
(RSS-to-email requires a Mailchimp plan that includes it. If yours doesn't, the alternative is a
GitHub Action that sends through the Mailchimp API. That would need an API key stored as a GitHub secret.)

## Neighborhood Councils + City of LA commissions (agenda inbox)

LA has no public feed of Neighborhood Council agendas. The city's **email notification service (ENS)**
works, though. A dedicated Gmail inbox is subscribed to:
- all 99 Neighborhood Councils
- 27 City boards and commissions: City Planning and all 7 Area Planning Commissions, Transportation,
  Public Works, Bicycle and Pedestrian Advisory, Mobility Plan street redesigns, Street Standards,
  Affordable Housing, and others (see `scraper/city_boards.json`)

`scraper/subscribe.py` did the sign-ups. It logs them in `data/subscriptions.json`, and re-running it only
adds lists that aren't done yet. `--all-boards` adds all 133 city board lists.

**How the reader works** (`scraper/nc_inbox.py`, runs with every update):
1. Logs into the inbox and reads only new emails from lacity.org.
2. Confirms subscription emails automatically. It only follows links on ens2.lacity.org.
3. For agenda emails, it downloads the attached or linked agenda PDF. If there's no PDF, it reads the email itself.
4. Works out which council or board sent it, and which area of LA that is.
5. Searches the agenda for the topics in `topics.json` and adds matching meetings to the page,
   calendar feed, and weekly email.

**To switch it on** (one time): in Gmail for the inbox, turn on 2-Step Verification, then create an
**App Password** (Google Account → Security → App passwords). In GitHub, go to *repo → Settings →
Secrets and variables → Actions* of the **peoplesvisionzero** repo and add `IMAP_USERNAME` (the Gmail address) and `IMAP_APP_PASSWORD`
(the 16-letter app password). Never put the password in code or chat.

## Running it by hand

```bash
cd urbanist-watch/scraper
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py                 # everything
python run.py --only metro    # one agency, for testing
```
Or on GitHub: *Actions → Urbanist Watch → Run workflow*.
