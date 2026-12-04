"""Phone numbers, in one place — backed by libphonenumber, no homemade regexes.

  - find(text): numbers found in free text (mechanical extraction; respects
    digit boundaries, so a slice of a Facebook id is not a phone).
  - normalize(numbers): the FINAL step of the build, over every member no
    matter where the number came from (mechanical, LLM, cache): valid RO/intl
    numbers -> E.164 (+40...), deduplicated; anything invalid is dropped.
"""

from __future__ import annotations

import logging

import phonenumbers

log = logging.getLogger("demnitari.phones")

REGION = "RO"


def positions(text: str) -> list[tuple[int, int, str]]:
    """(start, end, number as written) for every phone number in `text`."""
    return [(m.start, m.end, m.raw_string)
            for m in phonenumbers.PhoneNumberMatcher(text or "", REGION)]


def find(text: str) -> list[str]:
    """Phone numbers as written in `text` (raw; normalize() runs at the end)."""
    return [v for _, _, v in positions(text)]


def normalize(numbers: list[str], who: str = "") -> list[str]:
    out: list[str] = []
    for raw in numbers or []:
        try:
            nr = phonenumbers.parse(raw, REGION)
        except phonenumbers.NumberParseException:
            nr = None
        if nr is None or not phonenumbers.is_valid_number(nr):
            log.warning("invalid phone, dropped: %r (%s)", raw, who)
            continue
        e164 = phonenumbers.format_number(nr, phonenumbers.PhoneNumberFormat.E164)
        if e164 not in out:
            out.append(e164)
    return out
