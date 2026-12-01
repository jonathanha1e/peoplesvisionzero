"""Shared HTTP + PDF/HTML-to-text helpers."""
import html as htmllib
import io
import re
import time

import requests

HEADERS = {"User-Agent": "UrbanistWatch/1.0 (public agenda monitor; peoplesvisionzero.org)"}
_session = requests.Session()
_session.headers.update(HEADERS)


_S3_VHOST = re.compile(r"^https://([\w.-]*_[\w.-]*)\.s3\.amazonaws\.com/")


def get(url: str, *, timeout: int = 60, tries: int = 3, **kw) -> requests.Response:
    # Bucket names with "_" (Granicus attachments) fail TLS as subdomains; use the path-style URL.
    url = _S3_VHOST.sub(r"https://s3.amazonaws.com/\1/", url)
    last = None
    for attempt in range(tries):
        try:
            r = _session.get(url, timeout=timeout, allow_redirects=False, **kw)
            for _ in range(6):  # follow redirects ourselves so S3 links get rewritten too
                if r.status_code not in (301, 302, 303, 307, 308) or "location" not in r.headers:
                    break
                nxt = _S3_VHOST.sub(r"https://s3.amazonaws.com/\1/", requests.compat.urljoin(r.url, r.headers["location"]))
                r = _session.get(nxt, timeout=timeout, allow_redirects=False)
            if r.status_code < 500:
                r.raise_for_status()
                return r
            last = requests.HTTPError(f"{r.status_code} for {url}")
        except requests.RequestException as e:  # network blip: retry
            last = e
        time.sleep(2 * (attempt + 1))
    raise last


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6]|table|section)>", "\n\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    t = htmllib.unescape(h)
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", t)


def pdf_links(data: bytes, max_pages: int = 6) -> list[str]:
    """URLs behind clickable links in the first pages of a PDF (e.g. "Join via Zoom")."""
    import pdfplumber

    out = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages[:max_pages]:
                out += [h.get("uri") for h in (page.hyperlinks or []) if h.get("uri")]
    except Exception:
        pass
    return out


def html_links(html: str) -> list[str]:
    return re.findall(r'href=["\']([^"\']+)', html or "")


def pdf_to_text(data: bytes, max_pages: int = 60) -> str:
    import pdfplumber

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages[:max_pages]:
            pages.append(page.extract_text() or "")
            page.close()  # free each page's parsed objects; big agendas otherwise eat gigabytes
    return "\n\n".join(pages)
