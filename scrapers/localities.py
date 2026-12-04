"""Build site/data/localitati.json from the official SIRUTA nomenclature.

Source: INS via data.gov.ro (CSV, semicolon-separated, utf-8 with BOM,
ALL-CAPS names with legacy cedilla diacritics Ş/Ţ). A new resource is
published every semester under a new dataset id — update SIRUTA_URL then.

Row levels (NIV):
  1 = county   ("JUDEŢUL ALBA", plus "MUNICIPIUL BUCUREŞTI" for jud 40)
      -> only used to map SIRUTA's own county codes (Cluj=12, Călărași=51,
         Giurgiu=52 — NOT the electoral order) to constituency codes
  2 = administrative units ("MUNICIPIUL TURDA") — skipped: they duplicate
      their NIV-3 seat locality and users don't type "municipiul"
  3 = actual localities (cities proper, villages, Bucharest sectors)

Each output entry carries a precomputed "cauta" form (lowercase, no
diacritics) so the frontend autocomplete needs no unicode logic.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata

from scrapers.constituencies import CONSTITUENCIES

SIRUTA_URL = (
    "https://data.gov.ro/dataset/721c9059-5f87-4c79-9854-a1d5c18f58d5/"
    "resource/dac903f0-32b5-489a-89e7-2c80d96cf68d/download/siruta_s1_2026.csv"
)

# words kept lowercase inside names (Valea lui Mihai, Baia de Arieş...)
_CONNECTIVES = {"lui", "de", "din", "la", "cu", "pe", "sub", "cel", "lu"}

_CEDILLAS = str.maketrans({"Ş": "Ș", "ş": "ș", "Ţ": "Ț", "ţ": "ț"})


def _strip_diacritics(s: str) -> str:
    n = unicodedata.normalize("NFKD", s)
    return "".join(c for c in n if not unicodedata.combining(c))


def _titlecase_ro(name: str) -> str:
    words = []
    for i, word in enumerate(name.lower().split()):
        if i > 0 and word in _CONNECTIVES:
            words.append(word)
        else:
            # capitalize each hyphenated part: cluj-napoca -> Cluj-Napoca
            words.append("-".join(p.capitalize() for p in word.split("-")))
    return " ".join(words)


def build_localities(csv_text: str) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(csv_text), delimiter=";"))

    # SIRUTA county code -> constituency code, matched by county name
    const_by_name = {
        _strip_diacritics(c["nume"]).upper(): c["cod"] for c in CONSTITUENCIES
    }
    county_code: dict[str, str] = {}
    for r in rows:
        if r["NIV"] != "1":
            continue
        name = re.sub(r"^JUDE\S+\s+", "", r["DENLOC"])  # "JUDEŢUL ALBA" -> "ALBA"
        if "BUCURE" in name:
            county_code[r["JUD"]] = "B"
        else:
            county_code[r["JUD"]] = const_by_name[_strip_diacritics(name).upper()]

    localities = []
    for r in rows:
        if r["NIV"] != "3":
            continue
        name = _titlecase_ro(r["DENLOC"].translate(_CEDILLAS))
        localities.append(
            {
                "nume": name,
                "judet": county_code[r["JUD"]],
                "siruta": int(r["SIRUTA"]),
                "cauta": _strip_diacritics(name).lower(),
                # SIRUTA TIP as a rank: lower = more urban (9 = oraș reședință de
                # municipiu, 22/23 = sate). Used to order same-name matches so the
                # city Galați beats the village Galați din Alba.
                "rang": int(r["TIP"]),
            }
        )

    localities.append(
        {
            # cdep files national-minority MPs under the Diaspora constituency
            # (43), so this entry covers both — searching "minoritati" finds it.
            "nume": "Diaspora (în afara țării) sau minorități naționale",
            "judet": "DIA",
            "siruta": 0,
            "cauta": "diaspora in afara tarii sau minoritati nationale",
            "rang": 0,
        }
    )
    return localities


if __name__ == "__main__":
    import os
    import sys

    from scrapers.fetch import Fetcher

    out = sys.argv[1] if len(sys.argv) > 1 else "site/data/localitati.json"
    # data.gov.ro serves no charset header; requests would fall back to
    # ISO-8859-1 and mangle diacritics — the file is UTF-8 with BOM.
    csv_text = Fetcher().get(SIRUTA_URL).content.decode("utf-8-sig")
    localities = build_localities(csv_text)
    assert len(localities) > 12000, f"suspiciously few localities: {len(localities)}"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)  # data/ is generated, may be missing
    with open(out, "w", encoding="utf-8") as f:
        json.dump(localities, f, ensure_ascii=False, separators=(",", ":"))
    print(f"ok: {len(localities)} localities in {out}")
