"""Links (website + social networks), in one place — parsed, not guessed.

  - normalize_url(text): a real http(s) URL with a real hostname (labels +
    TLD), or None. "camera-deputaţilor/alin-colesa" is not a URL.
  - is_reachable(url): live check — does the site answer? Run once per website
    at the end of the build; an unreachable site is not published.
  - classify(url): the network the HOST belongs to ("facebook", "youtube"...)
    or "site". By host, not by substring.
  - normalize(contacts): over a contacts block — invalid URLs dropped, a
    "website" that is really a social profile moved to `socials`, each social
    filed under the network of its host, deduplicated.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

import requests

from scrapers.fetch import UA

log = logging.getLogger("demnitari.links")

_NETWORKS = {
    "facebook.com": "facebook", "fb.com": "facebook", "fb.me": "facebook",
    "instagram.com": "instagram",
    "linkedin.com": "linkedin",
    "youtube.com": "youtube", "youtu.be": "youtube",
    "tiktok.com": "tiktok",
    "x.com": "x", "twitter.com": "x",
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_RE = re.compile(rf"(?:{_LABEL}\.)+[a-z]{{2,}}")


# a URL written in free text: with a protocol, with www., or a bare domain on a common TLD
_IN_TEXT_RE = re.compile(
    r"(?<![\w@.-])(?:https?://|www\.)[^\s<>\"'()\[\]]+"
    r"|(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:ro|com|eu|org|net|md|info)\b(?:/[^\s<>\"'()\[\]]*)?",
    re.I)


def positions(text: str) -> list[tuple[int, int, str]]:
    """(start, end, URL as written) for every valid URL written in `text`."""
    out = []
    for m in _IN_TEXT_RE.finditer(text or ""):
        raw = m.group(0).rstrip(".,;:")
        if normalize_url(raw):
            out.append((m.start(), m.start() + len(raw), raw))
    return out


def normalize_url(text: str) -> str | None:
    if not isinstance(text, str) or not text.strip() or " " in text.strip():
        return None
    url = text.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or "@" in p.netloc or not _HOST_RE.fullmatch(host):
        return None
    return url


def is_reachable(url: str, timeout: int = 10, attempts: int = 2) -> bool:
    """Reachability check: one GET (redirects followed), retried once.

    Alive = the server gave a page (< 400) or refused US specifically (401/403/
    429: a WAF that blocks bots still serves browsers). Dead = DNS failure,
    connection refused, timeout, broken TLS, 404/410, 5xx.
    """
    error = None
    for _ in range(attempts):
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": UA},
                             allow_redirects=True, stream=True)
            r.close()
            if r.status_code < 400 or r.status_code in (401, 403, 429):
                log.debug("site %s -> %d", url, r.status_code)
                return True
            error = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            error = type(e).__name__
    log.warning("site unreachable (%s): %s", error, url)
    return False


def classify(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    for domain, network in _NETWORKS.items():
        if host == domain or host.endswith("." + domain):
            return network
    return "site"


def normalize(contacts: dict, who: str = "") -> None:
    """Fix `website` / `socials` of a member's contacts, in place."""
    candidates = [(None, contacts.get("website"))]  # (label from socials, value)
    for s in contacts.get("socials") or []:
        if isinstance(s, dict):
            candidates.extend(s.items())

    website, socials, seen = None, [], set()
    for label, raw in candidates:
        if not raw:
            continue
        url = normalize_url(raw)
        if url is None:
            log.warning("invalid link, dropped: %r (%s)", raw, who)
            continue
        key = url.split("://", 1)[1].removeprefix("www.").rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        network = classify(url)
        if network != "site":
            socials.append({network: url})
        elif label:  # a network we don't know by host (e.g. telegram) — it stays
            socials.append({label: url})
        else:
            website = url
    contacts["website"] = website
    contacts["socials"] = socials
