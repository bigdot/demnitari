"""Parsers for cdep.ro (Parlamentul României) — both chambers.

The constituency-grouped list lives at:
    https://www.cdep.ro/ords/pls/parlam/structura2015.de?leg=<an>&par=C          (deputies, cam=2)
    https://www.cdep.ro/ords/pls/parlam/structura2015.de?leg=<an>&par=C&cam=1    (senators)

HTML layout (same for both chambers):
  - one <table> per group of rows; constituency headers are rows like
        <tr><th colspan=4 bgcolor="#e0e0e0">Circumscriptia electorala nr. 1 -
            <a href=".../structura2015.ce?cir=1&leg=2024">ALBA</a></th></tr>
    NB: the displayed number ("nr. 1") is authoritative; the `cir=` URL param
    is a different internal id (off by one for some counties) — never use it.
  - member rows follow their constituency header:
        td[0] row number "1."
        td[1] <a href=".../structura2015.mp?idm=18&cam=2&leg=2024">Bara Nicolae-Adrian</a>
        td[2] <a href=".../structura2015.gp?idg=1&leg=2024">PSD<br></a>  (group, short name)
        td[3] contact cell: optional <a href="mailto:...">, optional external links.
              Data-quality quirk: external links are sometimes double-prefixed
              ("http://https://x.com/...") — strip the bogus leading "http://".

The dict keys of the parsed records (nume, deputati, birouri, ...) are the
Romanian data model and stay Romanian; only the code around them is English.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers import emails, links, phones

BASE ="https://www.cdep.ro"

# Parliament of the 2024-2028 legislature was validated in December 2024.
# History entries without an explicit "din <luna> <an>" started with the mandate.
LEG_START = "2024-12"

_CONST_RE = re.compile(r"Circumscriptia electorala nr\.\s*(\d+)\s*-")
_IDM_RE = re.compile(r"idm=(\d+)")

# Romanian month abbreviations as rendered on cdep.ro ("- din  iun. 2026")
_MONTHS = {"ian": 1, "feb": 2, "mar": 3, "apr": 4, "mai": 5, "iun": 6,
           "iul": 7, "aug": 8, "sep": 9, "oct": 10, "noi": 11, "nov": 11, "dec": 12}
_DATE_RE = re.compile(r"(%s)\.?\s+(\d{4})" % "|".join(_MONTHS))


def _clean_external(href: str) -> str:
    # fix "http://https://..." double-prefix typos from the source data
    return re.sub(r"^http://(?=https?://)", "", href.strip())


def parse_list(html: str) -> list[dict]:
    """Parse the par=C list into constituencies with their members.

    Returns: [{"nr": 1, "nume": "ALBA", "deputati": [member, ...]}, ...]
    ordered by constituency number as rendered in the page.
    """
    soup = BeautifulSoup(html, "lxml")
    constituencies: list[dict] = []
    current: dict | None = None

    for tr in soup.find_all("tr"):
        th = tr.find("th", string=None)
        header_text = tr.get_text(" ", strip=True)
        m = _CONST_RE.search(header_text) if th else None
        if m and tr.find("th"):
            name_link = tr.find("a")
            current = {
                "nr": int(m.group(1)),
                "nume": name_link.get_text(strip=True) if name_link else "",
                "deputati": [],
            }
            constituencies.append(current)
            continue

        if current is None:
            continue
        profile_link = tr.find("a", href=_IDM_RE)
        if not profile_link:
            continue

        href = profile_link["href"]
        idm = int(_IDM_RE.search(href).group(1))

        # group cell: "<a>PSD<br> afiliat</a>" for members merely affiliated to
        # a group (not full members). Use a separator so the two aren't glued
        # into "PSDafiliat"; split the suffix into a flag.
        group_link = tr.find("a", href=re.compile(r"structura2015\.gp\?"))
        group = group_link.get_text(" ", strip=True) if group_link else None
        group_affiliated = False
        if group and group.lower().endswith("afiliat"):
            group = group[: -len("afiliat")].strip()
            group_affiliated = True

        email = None
        ext_links = []
        for a in tr.find_all("a", href=True):
            h = a["href"]
            if h.startswith("mailto:") and "webmaster" not in h:
                # cdep also puts URLs under mailto: (e.g. a tiktok link)
                address = h.removeprefix("mailto:").strip()
                if emails.is_valid(address):
                    email = address
            elif h.startswith("http") and "cdep.ro" not in h:
                ext_links.append(_clean_external(h))

        current["deputati"].append(
            {
                "idm": idm,
                "nume_complet": profile_link.get_text(strip=True),
                "grup": group,
                "afiliat_grup": group_affiliated,
                "email": email,
                "linkuri": ext_links,
                "profil_url": urljoin(BASE, href),
            }
        )

    return constituencies


def _date_ym(text: str) -> str | None:
    """'iun. 2026' -> '2026-06' (Romanian month abbreviations)."""
    m = _DATE_RE.search(text)
    if not m:
        return None
    return f"{m.group(2)}-{_MONTHS[m.group(1)]:02d}"


def _history_from_section(box) -> tuple[str | None, dict[str, str]]:
    """Parse one mp-info-box2025 history section (party or group).

    Entries are <td> cells holding <a>NAME</a> plus an optional annotation:
        " - până în  iun. 2026"          (ended -> goes to history)
        " - din  iun. 2026"              (current, started mid-legislature)
        " - membru până în  iun. 2026"   (group flavour of the same)
    Cells with roles (Vicelider etc.) have no <a> and are skipped.
    An entry without "până în" is the current one. History keys are
    "<start>_<end>" in YYYY-MM, start defaulting to LEG_START.
    """
    current = None
    history: dict[str, str] = {}
    for td in box.find_all("td"):
        a = td.find("a", href=re.compile(r"structura2015\.(fp|gp)\?"))
        if not a:
            continue
        name = a.get_text(" ", strip=True)
        annotation = td.get_text(" ", strip=True).replace(name, "", 1)
        if "până în" in annotation:
            start = None
            if "din" in annotation.split("până în")[0]:
                start = _date_ym(annotation.split("până în")[0])
            end = _date_ym(annotation.split("până în")[1])
            history[f"{start or LEG_START}_{end}"] = name
        else:
            current = name
    return current, history


def _formation_logos(soup) -> dict[str, str]:
    """{formation name -> /aleg/ logo URL} for every party (Formaţiunea
    politică) and minority organization (Organizaţia minorităţilor naţionale)
    row. Covers current AND former formations, so each has its logo from the
    member's own profile — even parties no longer in Parliament."""
    logos: dict[str, str] = {}
    for title in ("formatiunea politica", "organiza"):
        box = _section(soup, title)
        if box is None:
            continue
        for tr in box.find_all("tr"):
            a = tr.find("a", href=re.compile(r"structura2015\.fp\?"))
            img = tr.find("img", src=re.compile(r"^/aleg/"))
            if a and img:
                logos[a.get_text(" ", strip=True)] = urljoin(BASE, img["src"])
    return logos


def _section(soup, title_prefix: str):
    """Find the mp-info-box2025 whose <h4> starts with the given prefix
    (diacritics-insensitive, e.g. 'formatiunea politica')."""
    import unicodedata

    def norm(s: str) -> str:
        s = unicodedata.normalize("NFKD", s)
        return "".join(c for c in s if not unicodedata.combining(c)).lower()

    for box in soup.find_all("div", class_="mp-info-box2025"):
        h4 = box.find("h4")
        if h4 and norm(h4.get_text(strip=True)).startswith(title_prefix):
            return box
    return None


def parse_profile(html: str) -> dict:
    """Parse a member profile page (same template for both chambers).

    Name comes from the mp-profile-name2025 element as "Prenume NUME" —
    the all-caps token(s) are the family name (unicode-aware: ADOMNICĂI).
    The CV button (pag=0 link) is rendered only for members with a
    published CV, so its absence means cv_url = None (no extra request).
    """
    soup = BeautifulSoup(html, "lxml")

    name_el = soup.find(class_="mp-profile-name2025")
    if name_el is None:
        # ORDS occasionally serves a 200 with an empty/error body; make it
        # a clear signal so the caller can refetch instead of AttributeError
        raise ValueError("profile without the mp-profile-name2025 element (invalid response?)")
    # element format: "Prenume NUME<br>funcție" — the name is before the first
    # <br>; a function ("chestor/vicepreşedinte/secretar al Camerei...") follows
    # it. Drop the <br> and everything after so the function stays out of the name.
    br = name_el.find("br")
    if br is not None:
        for sib in list(br.next_siblings):
            sib.extract()
        br.extract()
    surname_toks, given_toks = [], []
    for tok in name_el.get_text(" ", strip=True).split():
        (surname_toks if tok.isupper() else given_toks).append(tok)

    party, prev_parties = (None, {})
    box = _section(soup, "formatiunea politica")
    if box:
        party, prev_parties = _history_from_section(box)

    # National-minority MPs have no "Formaţiunea politică" section; instead they
    # have "Organizaţia minorităţilor naţionale" naming their minority
    # organization (legally NOT a party — Constitution art. 62 — so it goes in
    # its own field, not `partid`).
    organization = None
    box_org = _section(soup, "organiza")
    if box_org:
        a = box_org.find("a", href=re.compile(r"structura2015\.fp"))
        if a:
            organization = a.get_text(" ", strip=True)

    group, prev_groups = (None, {})
    box = _section(soup, "grupul parlamentar")
    if box:
        group, prev_groups = _history_from_section(box)

    photo_el = soup.find("img", src=re.compile(r"^/parlamentari/"))

    const_m = re.search(r"circumscrip\w*\s+electoral\w*\s+nr\.?\s*(\d+)",
                        soup.get_text(" ", strip=True), re.IGNORECASE)

    cv_link = soup.find("a", href=re.compile(r"idm=\d+[^\"]*pag=0"))

    # Office addresses as raw lines. No emoji/phone/site untangling here —
    # members format this section however they like (see Oana Murariu). The
    # LLM refinement stage (stage 2) cleans and splits contacts out of it.
    offices = []
    box = _section(soup, "biroul parlamentar")
    if box:
        for line in box.get_text("\n", strip=True).split("\n"):
            line = line.strip().rstrip(";").strip()
            if line and "@" not in line and not line.lower().startswith("biroul parlamentar"):
                offices.append(line)

    import unicodedata
    group_norm = "".join(c for c in unicodedata.normalize("NFKD", group or "")
                         if not unicodedata.combining(c)).lower()

    # LLM context: ONLY the relevant sections, not the whole page. Feeding the
    # full profile (committees, friendship groups, activity counters, ...) added
    # noise that made the LLM inconsistent run-to-run. A small, focused, stable
    # context -> deterministic output, and a stable profile_text_hash.
    parts = []
    name_box = soup.find(class_="mp-profile-name2025")
    if name_box:
        parts.append(name_box.get_text(" ", strip=True))
    details = soup.find(class_="mp-profile-details2025")
    if details:
        parts.append(details.get_text(" ", strip=True))
    for title in ("formatiunea politica", "organiza", "grupul parlamentar",
                  "biroul parlamentar"):
        box = _section(soup, title)
        if box is not None:
            parts.append(box.get_text("\n", strip=True))
    profile_text = re.sub(r"\n{2,}", "\n", "\n".join(parts))

    return {
        "nume": " ".join(surname_toks),
        "prenume": " ".join(given_toks),
        "partid": party,
        "partide_precedente": prev_parties,
        "organizatie": organization,  # minority organization (not a party)
        "grup_parlamentar": group,
        "grupuri_parlamentare_precedente": prev_groups,
        "afiliat": bool(group) and "neafilia" not in group_norm,
        "foto": urljoin(BASE, photo_el["src"]) if photo_el else None,
        "circumscriptie_nr": int(const_m.group(1)) if const_m else None,
        "cv_url": urljoin(BASE, cv_link["href"]) if cv_link else None,
        "birouri": offices,
        "text_profil": profile_text,
        "logo_formatiuni": _formation_logos(soup),  # {formation -> logo URL}
    }


_SOCIAL = {
    "facebook": re.compile(r"https?://(?:www\.)?facebook\.com/"),
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/"),
    "x": re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/"),
}


def _cv_soup(html: str) -> BeautifulSoup:
    """CV page with the site chrome stripped (header/footer/social bars carry
    the institution's own links on every page — not the member's contacts)."""
    soup = BeautifulSoup(html, "lxml")
    for el in soup.find_all(["header", "footer", "nav", "script", "style"]):
        el.decompose()
    for el in soup.find_all(class_=re.compile(r"footer|header2025|social")):
        el.decompose()
    # left columns (content-left, content-left2025) = the site's navigation
    # (legislatures, A-Z index, activity links); the CV lives in the right column
    for el in soup.find_all("div", class_=re.compile(r"^content-left")):
        el.decompose()
    return soup


def cv_text(html: str) -> str:
    """Cleaned free text of a CV page, handed to the LLM in stage 2 so it can
    pull phones / extra emails our mechanical parse_cv doesn't extract."""
    return _cv_soup(html).get_text(" ", strip=True)


CV_HEADER = 600      # the top of the CV (name, address, own contacts), sent as is
CV_CONTEXT = (200, 80)  # characters kept before / after a contact found below it


def cv_contacts(text: str) -> str:
    """What stage 2 gets from a CV: the header + every contact found in the rest
    of it, each with the text around it.

    The LLM only takes contacts out of a CV, and academic CVs run to 37k
    characters — so instead of the whole text (or a blind cut that loses what
    sits past it) the emails / phones / URLs are located mechanically over the
    WHOLE CV and handed over with enough context to tell whose they are
    ("Editor al blogului www.x.ro" vs "Universitatea Y, site de internet www.y.ro").

    The output is part of the (Romanian) LLM prompt and of the cache hash, so
    its labels — "ANTET:", "CONTACT [...] CONTEXT:", "telefon" — stay as they are.
    """
    text = " ".join((text or "").split())
    if not text:
        return ""
    found = sorted(
        [(s, e, "email", v) for s, e, v in emails.positions(text)]
        + [(s, e, "telefon", v) for s, e, v in phones.positions(text)]
        + [(s, e, "url", v) for s, e, v in links.positions(text)])
    email_spans = [(s, e) for s, e, kind, _ in found if kind == "email"]
    fragments: list[dict] = []
    seen: set[str] = set()
    for s, e, kind, v in found:
        if kind == "url" and any(a <= s and e <= b for a, b in email_spans):
            continue  # the domain of an email, not a link
        key = v.lower().rstrip("/")
        if key in seen:
            continue  # same value, further down the CV — the first occurrence is enough
        seen.add(key)
        if s < CV_HEADER:
            continue  # the model already sees it in the header
        if fragments and s - fragments[-1]["e"] < CV_CONTEXT[1]:
            fragments[-1]["values"].append(f"{kind}: {v}")  # same place in the CV
            fragments[-1]["e"] = e
        else:
            fragments.append({"s": s, "e": e, "values": [f"{kind}: {v}"]})

    lines = [f"ANTET: {text[:CV_HEADER]}"]
    for f in fragments:
        context = text[max(CV_HEADER, f["s"] - CV_CONTEXT[0]):f["e"] + CV_CONTEXT[1]]
        lines.append(f"CONTACT [{'; '.join(f['values'])}] CONTEXT: …{context}…")
    return "\n".join(lines)


def parse_cv(html: str) -> dict:
    """Extract personal contacts from a member CV page (pag=0).

    Two CV formats exist: the new Europass table (class cveuro2025) and a
    legacy free-form layout ("E-mail: x@y.com" lines, some with a PDF link).
    Instead of parsing each format, strip the site chrome (header, footer,
    social bars — which carry the institution's own facebook/twitter links
    on every page) and regex the remaining content for emails and socials.
    Official @cdep.ro / @senat.ro addresses are the parliamentary contact, not
    "other contacts", so they are excluded here.
    """
    soup = _cv_soup(html)

    contacts: dict[str, str] = {}

    text = soup.get_text(" ", strip=True)
    for email in emails.find(text):
        if not email.lower().endswith(("@cdep.ro", "@senat.ro")):
            contacts["email"] = email
            break

    for a in soup.find_all("a", href=True):
        href = _clean_external(a["href"])
        for network, pat in _SOCIAL.items():
            if network not in contacts and pat.match(href):
                contacts[network] = href

    return contacts
