"""Standalone: harvest party logos from cdep profiles into site/data/sigle/.

For every party a member has ever been in (current AND former), the logo is in
that member's own 'Formaţiunea politică' section — so even parties no longer in
Parliament have a logo somewhere. This scans all published members' profiles,
downloads each unique party logo, and writes a manifest {party name -> path}.

Run manually for now to build the frontend:
    uv run python -m scrapers.harvest_logos
Folded into the daily scrape later.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from scrapers.cdep import _section
from scrapers.fetch import Fetcher

DATA = Path("site/data")
OUT = DATA / "sigle"

# formations with no cdep logo but a manufactured logo bundled in the repo
# (e.g. MPs elected as independents). The files are committed; not downloaded.
MANUAL = {"Indep.": "sigle/indep.svg"}


def formation_logos(html: str) -> dict[str, str]:
    """{name -> /aleg/ logo URL} for every party (Formaţiunea politică) AND
    minority organization (Organizaţia minorităţilor naţionale) row."""
    soup = BeautifulSoup(html, "lxml")
    logos: dict[str, str] = {}
    for title in ("formatiunea politica", "organiza"):
        box = _section(soup, title)
        if box is None:
            continue
        for tr in box.find_all("tr"):
            a = tr.find("a", href=re.compile(r"structura2015\.fp\?"))
            img = tr.find("img", src=re.compile(r"^/aleg/"))
            if a and img:
                src = img["src"]
                logos[a.get_text(" ", strip=True)] = (
                    src if src.startswith("http") else "https://www.cdep.ro" + src
                )
    return logos


def main() -> None:
    fetcher = Fetcher()

    # every party a member has been in (current + former), and one profile that
    # contains it — we only need ONE member per party, not all 464 profiles.
    needed: set[str] = set()
    profile_for: dict[str, str] = {}
    for f in (DATA / "parlamentari").glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        for m in d["deputati"] + d["senatori"]:
            parties = list((m.get("partide_precedente") or {}).values())
            if m.get("partid_long"):
                parties.append(m["partid_long"])
            if m.get("organizatie"):  # minority organizations
                parties.append(m["organizatie"])
            for p in parties:
                needed.add(p)
                profile_for.setdefault(p, m["profil_url"])

    # minimal set of profiles that covers every party (one per party; a
    # party-switcher's profile covers several, so the union is small)
    urls = sorted(set(profile_for.values()))
    print(f"{len(needed)} parties, {len(urls)} profiles to fetch")

    party_logo: dict[str, str] = {}
    for i, url in enumerate(urls, 1):
        for name, logo in formation_logos(fetcher.get(url).text).items():
            party_logo.setdefault(name, logo)
        print(f"  {i}/{len(urls)} — {len(party_logo)}/{len(needed)} logos")
        if needed <= party_logo.keys():
            break  # we have them all

    OUT.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, str] = {}
    for name in sorted(needed):
        if name in MANUAL:  # manufactured logo (already in repo)
            manifest[name] = MANUAL[name]
            print(f"  {name} -> {MANUAL[name]} (manufactured)")
            continue
        logo = party_logo.get(name)
        if not logo:
            print(f"  NO LOGO: {name}")  # markers like 'Fără adeziune...'
            continue
        fname = logo.rsplit("/", 1)[-1]  # e.g. psd2016.jpg
        (OUT / fname).write_bytes(fetcher.get(logo).content)
        manifest[name] = f"sigle/{fname}"
        print(f"  {name} -> {fname}")

    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"ok: {len(manifest)}/{len(needed)} logos in {OUT}")


if __name__ == "__main__":
    main()
