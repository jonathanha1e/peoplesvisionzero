"""Peoples Vision Zero branded emails.

Matches peoplesvisionzero.org: PVZ logo, yellow (#F5C800) rule under the header,
titles in a yellow box with a black border, Comic Neue text, yellow-bordered
callouts, yellow buttons with black borders.

Write a campaign as simple text (Markdown-ish) and turn it into email HTML:

    python pvz_email.py my-campaign.md            # writes my-campaign.html next to it

Campaign file format:

    ---
    subject: Join us Saturday on Sunset
    preheader: One line that shows in the inbox preview
    hero: https://peoplesvisionzero.org/wp-content/uploads/DSC4687-scaled.jpg   (optional photo)
    ---
    # Big title (goes in the yellow box)

    Normal paragraphs. **bold**, *italic*, [links](https://example.com).

    > A callout with a yellow bar on the left.

    - bullet lists
    1. numbered lists

    [button: RSVP now](https://example.com)

    ## Section heading

    ![photo description](https://link-to-image.jpg)

    ---          (a divider)

Other code (the Urbanist Watch emails) can call page(...) directly with ready-made HTML.
"""
import html
import re
import sys
from pathlib import Path

YELLOW = "#F5C800"
INK = "#111111"
TEXT = "#444444"
MUTED = "#777777"
LINE = "#e8e8e8"
FONT = "'Comic Neue','Comic Sans MS','Comic Sans','Chalkboard SE','Chalkboard',sans-serif"
LOGO = "https://peoplesvisionzero.org/wp-content/uploads/cropped-pvz-logo-1-scaled-1-192x192.png"
SITE = "https://peoplesvisionzero.org"
DONATE = "https://ko-fi.com/peoplesvisionzero"
INSTAGRAM = "https://instagram.com/peoplesvisionzero"
VOLUNTEER = "https://peoplesvisionzero.org/volunteer/"
CROSSWALK = "https://peoplesvisionzero.org/request-a-crosswalk"

# Reusable inline styles (email clients ignore most <style> rules, so everything is inline).
P = f"margin:0 0 16px;font-family:{FONT};font-size:17px;line-height:1.6;color:{TEXT}"
H2 = f"margin:26px 0 10px;font-family:{FONT};font-size:22px;line-height:1.3;font-weight:700;color:{INK}"
A = f"color:{INK};text-decoration:underline;text-decoration-color:{YELLOW};text-decoration-thickness:2px"


def title_box(text: str) -> str:
    """The yellow, black-bordered title box from the website ("About Us")."""
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 22px">'
            f'<tr><td style="background:{YELLOW};border:3px solid {INK};padding:10px 18px;font-family:{FONT};'
            f'font-size:30px;line-height:1.15;font-weight:700;color:{INK}">{text}</td></tr></table>')


def button(text: str, url: str) -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:6px 0 22px">'
            f'<tr><td style="background:{YELLOW};border:2px solid {INK}">'
            f'<a href="{html.escape(url)}" style="display:inline-block;padding:12px 22px;font-family:{FONT};font-size:17px;'
            f'font-weight:700;color:{INK};text-decoration:none">{text}</a></td></tr></table>')


def button_row(buttons: list[tuple[str, str]], primary: int = 0) -> str:
    """Several buttons side by side (they wrap on phones). buttons[primary] is yellow, the rest white."""
    cells = "".join(
        f'<a href="{html.escape(url)}" style="display:inline-block;margin:0 8px 10px 0;padding:10px 16px;'
        f'background:{YELLOW if i == primary else "#ffffff"};border:2px solid {INK};font-family:{FONT};font-size:15px;'
        f'font-weight:700;color:{INK};text-decoration:none">{text}</a>'
        for i, (text, url) in enumerate(buttons))
    return f'<div style="margin:4px 0 18px">{cells}</div>'


def support_buttons() -> str:
    """The standard 'get involved' block for PVZ emails."""
    return (f'<h2 style="{H2}">Get involved</h2>'
            f'<p style="{P}">People\'s Vision Zero is all volunteers. Here\'s how to help make LA\'s streets safer:</p>'
            + button_row([("Donate", DONATE), ("Volunteer", VOLUNTEER), ("Follow on Instagram", INSTAGRAM)]))


def callout(inner: str) -> str:
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 20px">'
            f'<tr><td style="border-left:5px solid {YELLOW};padding:4px 0 4px 18px;font-family:{FONT};font-size:19px;'
            f'line-height:1.5;font-weight:700;color:{INK}">{inner}</td></tr></table>')


def divider() -> str:
    return f'<hr style="border:0;border-top:2px solid {LINE};margin:26px 0">'


def page(body_html: str, *, preheader: str = "", hero: str | None = None, footer_image: str | None = None,
         footer_note: str = "",
         update_link: str = "*|UPDATE_PROFILE|*", unsub_link: str = "*|UNSUB|*") -> str:
    """Wrap body HTML in the full PVZ email: header, optional hero photo, footer."""
    foot_img = (f'<tr><td style="padding:0"><img src="{html.escape(footer_image)}" width="640" alt="" '
                f'style="display:block;width:100%;max-width:640px;height:auto;border:0"></td></tr>') if footer_image else ""
    hero_html = (f'<tr><td style="padding:0"><img src="{html.escape(hero)}" width="640" alt="" '
                 f'style="display:block;width:100%;max-width:640px;height:auto;border:0"></td></tr>') if hero else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting"><title></title>
<link href="https://fonts.googleapis.com/css2?family=Comic+Neue:wght@400;700&display=swap" rel="stylesheet">
<style>
  body {{ margin:0; padding:0; background:#f4f4f2; }}
  a {{ color:{INK}; }}
  @media (max-width:620px) {{ .px {{ padding-left:20px !important; padding-right:20px !important; }} }}
</style></head>
<body style="margin:0;padding:0;background:#f4f4f2">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{html.escape(preheader)}&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f4f4f2">
<tr><td align="center" style="padding:24px 10px">
  <table role="presentation" width="640" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:640px;background:#ffffff">
    <tr><td class="px" style="padding:18px 32px;border-bottom:5px solid {YELLOW}">
      <a href="{SITE}" style="text-decoration:none"><img src="{LOGO}" width="64" height="64" alt="Peoples Vision Zero" style="display:block;border:0"></a>
    </td></tr>
    {hero_html}
    <tr><td class="px" style="padding:30px 32px 14px;font-family:{FONT};font-size:17px;line-height:1.6;color:{TEXT}">
      {body_html}
    </td></tr>
    {foot_img}
    <tr><td class="px" style="background:{INK};padding:22px 32px;font-family:{FONT};font-size:13.5px;line-height:1.6;color:#cccccc">
      <div style="font-size:16px;font-weight:700;color:#ffffff;margin-bottom:4px">People's Vision Zero</div>
      {footer_note}
      <a href="{SITE}" style="color:{YELLOW}">peoplesvisionzero.org</a> &nbsp;·&nbsp;
      <a href="{update_link}" style="color:{YELLOW}">Update your preferences</a> &nbsp;·&nbsp;
      <a href="{unsub_link}" style="color:#cccccc">Unsubscribe</a>
      <div style="margin-top:10px;color:#888888;font-size:12px">*|LIST:ADDRESSLINE|*</div>
    </td></tr>
  </table>
</td></tr></table>
</body></html>"""


# ---------- simple text → email HTML ----------

def _inline(t: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", lambda m: f'<img src="{m[2]}" alt="{m[1]}" width="576" style="display:block;width:100%;max-width:576px;height:auto;border:0;margin:6px 0 18px">', t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m[2]}" style="{A}">{m[1]}</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", rf'<strong style="color:{INK}">\1</strong>', t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", t)
    return t


def markdown_to_email(text: str) -> tuple[dict, str]:
    meta = {}
    m = re.match(r"\s*---\s*\n(.*?)\n---\s*\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            if k.strip():
                meta[k.strip().lower()] = v.strip()
        text = text[m.end():]
    out, para, lst, lst_kind = [], [], [], None

    def flush():
        nonlocal para, lst, lst_kind
        if para:
            out.append(f'<p style="{P}">{_inline(" ".join(para))}</p>')
            para = []
        if lst:
            tag = "ol" if lst_kind == "ol" else "ul"
            items = "".join(f'<li style="margin:0 0 8px">{_inline(i)}</li>' for i in lst)
            out.append(f'<{tag} style="margin:0 0 18px;padding-left:24px;font-family:{FONT};font-size:17px;line-height:1.55;color:{TEXT}">{items}</{tag}>')
            lst, lst_kind = [], None

    quote = []
    for raw in text.splitlines() + [""]:
        line = raw.rstrip()
        if line.startswith(">"):
            flush(); quote.append(line.lstrip("> ").strip()); continue
        if quote:
            out.append(callout(_inline(" ".join(quote)))); quote = []
        if not line.strip():
            flush(); continue
        if line.startswith("# "):
            flush(); out.append(title_box(_inline(line[2:].strip()))); continue
        if line.startswith("## ") or line.startswith("### "):
            flush(); out.append(f'<h2 style="{H2}">{_inline(line.lstrip("#").strip())}</h2>'); continue
        if re.fullmatch(r"\s*(---|\*\*\*)\s*", line):
            flush(); out.append(divider()); continue
        b = re.fullmatch(r"\s*\[button:\s*(.+?)\]\((\S+)\)\s*", line, re.I)
        if b:
            flush(); out.append(button(_inline(b[1]), b[2])); continue
        if re.fullmatch(r"\s*!\[[^\]]*\]\(\S+\)\s*", line):
            flush(); out.append(_inline(line.strip())); continue
        li = re.match(r"\s*([-*•]|\d+[.)])\s+(.*)", line)
        if li:
            kind = "ol" if li[1][0].isdigit() else "ul"
            if para or (lst and kind != lst_kind):
                flush()
            lst_kind = kind; lst.append(li[2]); continue
        if lst:
            flush()
        para.append(line.strip())
    flush()
    return meta, "\n".join(out)


def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    src = Path(sys.argv[1])
    meta, body = markdown_to_email(src.read_text(encoding="utf-8"))
    out = src.with_suffix(".html")
    out.write_text(page(body, preheader=meta.get("preheader", ""), hero=meta.get("hero") or None), encoding="utf-8")
    print(f"Wrote {out}" + (f"  (subject: {meta['subject']})" if meta.get("subject") else ""))


if __name__ == "__main__":
    main()
