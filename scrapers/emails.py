"""Email addresses, in one place — same idea as phones.py.

  - find(text): addresses found in free text (mechanical extraction).
  - validate(email, uid): what an address IS for that member, decided BEFORE it
    is put in any field:
        "official" the member's own chamber domain — a deputy (uid "2:…") only
                   @cdep.ro, a senator (uid "1:…") only @senat.ro;
        "other"    any other well-formed, non-parliament address;
        None       not admitted: malformed, or a parliament address of the other
                   chamber (a past mandate's mailbox, closed when it ended).
  - admit(candidates, uid): builds (official_email, other_emails) out of
    candidate addresses, through validate. Used by the scrape when it assembles
    a member and on whatever the LLM proposes.

The pattern is the usual practical subset of RFC 5322: the local part is
letters/digits and `._%+-` (no `/`, no `:` — a URL is not an email), the domain
is made of RFC 1035 labels (the HTML5/WHATWG definition) and ends in a TLD.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger("demnitari.emails")

# the chamber from the uid ("<cam>:<idm>"): 2 = deputy, 1 = senator
CHAMBER_DOMAIN = {"2": "cdep.ro", "1": "senat.ro"}

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_EMAIL = rf"[A-Za-z0-9._%+-]+@(?:{_LABEL}\.)+[A-Za-z]{{2,}}"
# \w in the look-arounds: an address glued to a non-ASCII word ("Bucureşti.x@gov.ro")
# is skipped whole, not cut in the middle of the word
_IN_TEXT_RE = re.compile(rf"(?<![\w.%+/-]){_EMAIL}(?![\w-])")
_FULL_RE = re.compile(_EMAIL)


def positions(text: str) -> list[tuple[int, int, str]]:
    """(start, end, address) for every email address written in `text`."""
    return [(m.start(), m.end(), m.group(0)) for m in _IN_TEXT_RE.finditer(text or "")]


def find(text: str) -> list[str]:
    """Email addresses as written in `text`."""
    return [v for _, _, v in positions(text)]


def is_valid(email: str) -> bool:
    return isinstance(email, str) and _FULL_RE.fullmatch(email.strip()) is not None


def validate(email: str, uid: str) -> str | None:
    """"official" / "other" / None (not admitted) — see the module docstring."""
    if not is_valid(email):
        return None
    domain = email.strip().lower().rsplit("@", 1)[-1]
    if domain == CHAMBER_DOMAIN.get(str(uid).split(":", 1)[0]):
        return "official"
    if domain in CHAMBER_DOMAIN.values():
        return None
    return "other"


def admit(candidates: list, uid: str, who: str = "") -> tuple[str | None, list[str]]:
    """(official_email, other_emails) built from the admitted candidates."""
    official, others = None, []
    for raw in candidates:
        if not raw:
            continue
        kind = validate(raw, uid)
        if kind is None:
            log.warning("email not admitted: %r (%s %s)", raw, uid, who)
            continue
        email = raw.strip()
        if kind == "official":
            official = official or email
        elif email.lower() not in (a.lower() for a in others):
            others.append(email)
    return official, others
