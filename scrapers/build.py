"""Assemble the final per-member records and validate the dataset.

Merging rules (one member = data from up to 4 sources):
  - par=C list   -> short group name (PSD), official email (deputies),
                    social links, profil_url
  - profile      -> everything else (name split, party/group history,
                    photo, offices, cv_url)
  - cv (optional)          -> personal email + socials -> other contacts
  - bio senat.ro (optional) -> official @senat.ro email, phone, offices
The short group name from the list wins over the profile's long form
("PSD" vs "Grupul parlamentar al Partidului Social Democrat").

The record fields (nume, partid, deputati, ...) and everything written to disk
are the Romanian data model and stay Romanian; the code around them is English.
"""

from __future__ import annotations

import logging
import re
import time

from scrapers import emails, links

log = logging.getLogger("demnitari.build")

# thresholds: legislature 2024-2028 has 331 deputies / 134 senators;
# anything far below means a broken scrape, not a real shrink
MIN_DEPUTIES = 250
MIN_SENATORS = 100

# escalating waits before refetching an invalid (rate-limited) profile page
_REFETCH_PAUSES = (10, 30)


import unicodedata


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


# party long name -> short form (2024-2028 legislature). Keyed by normalized
# (diacritics-insensitive) long name. Unknown parties fall back to their long
# form and the LLM can shorten them; add new ones here as they appear.
_PARTY_ABBREV = {
    "partidul social democrat": "PSD",
    "partidul national liberal": "PNL",
    "uniunea salvati romania": "USR",
    "alianta pentru unirea romanilor": "AUR",
    "uniunea democrata maghiara din romania": "UDMR",
    "partidul oamenilor tineri": "POT",
    "partidul umanist social liberal": "PUSL",
    "partidul s.o.s. romania": "SOS",
    "s.o.s. romania": "SOS",
    "partidul miscarea populara": "PMP",
    "forta dreptei": "FD",
    "reper": "REPER",
}

# markers cdep puts in the party slot when a member has NO current party
_NO_PARTY = ("fara adeziune", "grupul parlamentar", "deputati neafiliati",
             "senatori neafiliati", "neafiliat")


def _short_party(name: str | None) -> str | None:
    """Short form of a party name, or the name itself if unknown/None."""
    if not name:
        return None
    return _PARTY_ABBREV.get(_norm(name), name)


def _current_party(party: str | None) -> str | None:
    """Current party long form, or None when it's a 'no party' marker."""
    if party and any(m in _norm(party) for m in _NO_PARTY):
        return None
    return party


def _mandate_party(prev_parties: dict, current_party):
    """Party the member was elected with = earliest entry in the party history
    (keys "YYYY-MM_YYYY-MM", sorted by start). Empty history means they never
    switched, so the current party is the one they won the seat with."""
    if prev_parties:
        first = min(prev_parties, key=lambda k: k.split("_")[0])
        return prev_parties[first]
    return current_party


def assemble_member(
    list_entry: dict, profile: dict, cv: dict | None, bio: dict | None,
    cv_text: str = "",
) -> dict:
    # single contacts structure (mechanical baseline; the LLM cleans/enriches it)
    socials: list[dict] = []
    other_emails: list[str] = []
    numbers: list[str] = []
    website = None

    def _add_link(kind, url):
        nonlocal website
        if kind == "site":
            website = website or url
        else:
            socials.append({kind: url})

    for url in list_entry.get("linkuri", []):
        _add_link(links.classify(url), url)
    for key, value in (cv or {}).items():
        if key == "email":
            other_emails.append(value)
        else:
            _add_link(key, value)
    if bio and bio.get("telefon"):
        numbers.append(bio["telefon"])

    # idm is per-chamber (deputy idm=1 != senator idm=1), so the global cache
    # key is chamber + idm. cam=2 deputies, cam=1 senators (from the profil URL).
    cam_m = re.search(r"cam=(\d+)", list_entry["profil_url"])
    uid = f"{cam_m.group(1) if cam_m else '?'}:{list_entry['idm']}"

    # the contact email listed by the source, then the one from the CV — each
    # validated before it goes into a field: official is only the domain of the
    # member's own chamber (deputy @cdep.ro, senator @senat.ro), the rest are
    # plain emails, the other chamber's domain is not admitted
    official_email, other_emails = emails.admit(
        [list_entry.get("email"), (bio or {}).get("email"), *other_emails],
        uid, who=list_entry.get("nume", ""))

    contacts = {
        "official_email": official_email,
        "other_emails": other_emails,
        "offices": profile.get("birouri") or (bio or {}).get("birouri") or [],
        "numbers": numbers,
        "socials": socials,
        "website": website,
    }
    # the parsed links: invalid URL dropped, each network by its host, no duplicates
    links.normalize(contacts, who=list_entry.get("nume", ""))

    import json as _json

    from scrapers.llm import hash_text

    # party the seat was won with = earliest entry in the party history (period
    # keys are "YYYY-MM_YYYY-MM"); if they never switched, it's the current one.
    mandate_long = _mandate_party(profile["partide_precedente"], profile["partid"])
    party_long = _current_party(profile["partid"])  # None on 'no party' markers
    # a member with no current party and no minority organization is an
    # independent de facto ("Indep." or "Fără adeziune" both mean no party)
    if party_long is None and not profile.get("organizatie"):
        party_long = "Indep."

    entity = {
        "uid": uid,
        "idm": list_entry["idm"],
        "nume": profile["nume"],
        "prenume": profile["prenume"],
        "afiliat": profile["afiliat"],
        # afiliere: member is only *affiliated* to their group (not a full
        # member) — distinct from `afiliat` (has a group at all vs Neafiliat)
        "afiliere": "afiliat" if list_entry.get("afiliat_grup") else None,
        # grup: short (from the list); grup_long: full name (from the profile)
        "grup": list_entry.get("grup") or _short_party(profile.get("grup_parlamentar")),
        "grup_long": profile.get("grup_parlamentar"),
        "grupuri_parlamentare_precedente": profile["grupuri_parlamentare_precedente"],
        # partid: short current; partid_long: full current; both None if they left
        "partid": _short_party(party_long),
        "partid_long": party_long,
        "partid_mandat": _short_party(mandate_long),  # short only, per UI
        "partide_precedente": profile["partide_precedente"],
        # minority organization (national-minority MPs; not a party)
        "organizatie": profile.get("organizatie"),
        "foto": profile["foto"],
        "profil_url": list_entry["profil_url"],
        "cv_url": profile["cv_url"],
        "contacts": contacts,
    }
    # Cache key = checksum over the profile text AND the whole mechanical record
    # (structure + values). Computed pre-LLM, so it's deterministic from the
    # source. If the schema changes (a field added/renamed) or any mechanical
    # value changes, the hash changes -> cache miss -> re-correction, with no
    # need to manually delete the old JSON when the schema evolves.
    entity["profile_text_hash"] = hash_text(
        profile.get("text_profil", ""),
        cv_text,  # CV goes to the LLM now, so a CV-only change must re-refine
        _json.dumps(entity, sort_keys=True, ensure_ascii=False),
    )
    return entity


def validate(constituencies: list[dict]) -> None:
    """Fail loudly rather than publish partial/suspicious data."""
    if len(constituencies) != 43:
        raise ValueError(f"expected 43 constituencies, got {len(constituencies)}")
    deputies = sum(len(c["deputati"]) for c in constituencies)
    senators = sum(len(c["senatori"]) for c in constituencies)
    if deputies < MIN_DEPUTIES:
        raise ValueError(f"too few deputies: {deputies} < {MIN_DEPUTIES}")
    if senators < MIN_SENATORS:
        raise ValueError(f"too few senators: {senators} < {MIN_SENATORS}")
    for c in constituencies:
        if not c["deputati"] or not c["senatori"]:
            raise ValueError(f"empty constituency: nr. {c['nr']} ({c['cod']})")


def write_json(constituencies: list[dict], out_dir, meta: dict) -> None:
    """Write parlamentari/<COD>.json + meta.json under out_dir."""
    import datetime
    import json
    from pathlib import Path

    out = Path(out_dir)
    (out / "parlamentari").mkdir(parents=True, exist_ok=True)
    for c in constituencies:
        content = {
            "circumscriptie": {"cod": c["cod"], "nume": c["nume"], "nr": c["nr"]},
            "actualizat": datetime.date.today().isoformat(),
            "deputati": c["deputati"],
            "senatori": c["senatori"],
        }
        (out / "parlamentari" / f"{c['cod']}.json").write_text(
            json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    meta = {**meta, "actualizat": datetime.datetime.now().isoformat(timespec="seconds")}
    (out / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"
    )


LIST_URL = "https://www.cdep.ro/ords/pls/parlam/structura2015.de?leg={leg}&par=C"
SENAT_LIST_URL = "https://www.senat.ro/FisaSenatori.aspx"
SENAT_PAGE_URL = "https://www.senat.ro/FisaSenator.aspx?ParlamentarID={guid}"


def _apply_refinement(entity: dict, refinement: dict) -> None:
    """Merge the LLM-corrected fields onto the mechanical entity.

    The LLM corrects the whole record from the profile text: name (title
    stripped), group + affiliation, current party, and the contact section.
    Identity/structural fields (uid, idm, profil_url, foto) are never touched.
    """
    # LLM only refines when it returns a value (e.g. shortens an unmapped party);
    # the mechanical baseline already handles null-on-marker for partid.
    for key in ("nume", "prenume", "grup", "partid", "partid_mandat"):
        if refinement.get(key):
            entity[key] = refinement[key]
    if "afiliere" in refinement:
        entity["afiliere"] = refinement["afiliere"]

    # contacts: the LLM cleans/enriches the whole block from the office text +
    # CV — replace the mechanical baseline with the validated LLM version, but
    # keep the mechanical value for any sub-field the LLM left empty.
    if refinement.get("contacts"):
        r = refinement["contacts"]
        c = entity["contacts"]
        c["official_email"] = r.get("official_email") or c["official_email"]
        c["website"] = r.get("website") or c["website"]
        for key in ("other_emails", "offices", "numbers", "socials"):
            if r.get(key):
                c[key] = r[key]


# the pauses (seconds) between retries of a failed LLM batch; they run in the
# retry worker, so they don't hold up the following batches
_LLM_RETRY_PAUSES = (5, 15, 45)

# members per prompt. What hurts the model's attention is the volume of text: at
# 50 it skipped members, at 10 it still missed CV additions in the ~35k
# character batches (alone it got them every time). Measured with CVs sent
# whole (cut at 5000); now only cdep.cv_contacts leaves the CV.
LLM_BATCH = 5


def refine_stage2(constituencies: list[dict], texts_dir, client,
                  previous: dict | None, batch: int | None = None) -> tuple[int, set]:
    """Stage 2: LLM record correction, run after the mechanical scrape.

    Cache: a member whose profile_text_hash matches the previous publish
    reuses that entity's stored refinement (no LLM call) — nothing on the
    profile changed. The rest are sent to the LLM in batches of `batch`,
    reading their profile text from the tmp files stage 1 wrote. Returns the
    number of LLM requests made.

    NB: when the entity SCHEMA changes, the previously published JSON is
    incompatible — back it up and delete it so the scrape runs with no
    previous publish (everyone re-corrected). The hash only tracks profile
    text, not schema, on purpose (daily operation only re-runs changed profiles).

    No client (no API key) leaves the mechanical result untouched. A failed
    batch leaves its members mechanical; since a failure is NOT cached as a
    hit, they are retried on the next build.
    """
    from pathlib import Path

    members = [m for c in constituencies for m in c["deputati"] + c["senatori"]]
    previous = previous or {}
    to_refine = []
    for e in members:
        prev = previous.get(e["uid"])
        if prev and prev.get("profile_text_hash") == e["profile_text_hash"] \
                and prev.get("_rafinare") is not None:
            e["_rafinare"] = prev["_rafinare"]  # cache hit — profile unchanged
            _apply_refinement(e, e["_rafinare"])
        else:
            e["_rafinare"] = None
            to_refine.append(e)

    log.info("stage 2: %d of %d members need the LLM (%d from cache)",
             len(to_refine), len(members), len(members) - len(to_refine))
    if client is None or not to_refine:
        return 0, set()

    # fields handed to the LLM as the mechanical record to correct — the full
    # record (short AND long forms), so it has complete context. No internal/
    # structural fields (uid, foto, hashes, profil_url stay ours).
    RECORD_FIELDS = ("nume", "prenume", "grup", "grup_long", "afiliere",
                     "partid", "partid_long", "partid_mandat", "contacts")

    import threading
    from concurrent.futures import ThreadPoolExecutor

    batch = batch or LLM_BATCH
    failed: set[str] = set()  # uids whose batch failed (stage2 not done -> retry)
    total = (len(to_refine) + batch - 1) // batch

    def apply(chunk, result):
        # the entities are modified ONLY from the main thread
        for e in chunk:
            if e["uid"] not in result:
                # the prompt asks for ALL ids; a missing one = the model skipped
                # it, not "it's clean" -> stays None (uncached) and is redone
                failed.add(e["uid"])
                continue
            fields = result[e["uid"]]
            # explicit {} = checked, nothing to change -> cache HIT next time
            e["_rafinare"] = fields or {}
            if fields:
                _apply_refinement(e, fields)
        skipped = [e["uid"] for e in chunk if e["uid"] not in result]
        if skipped:
            log.warning("stage 2: the model skipped %d ids in the batch: %s", len(skipped), skipped)

    stop = threading.Event()

    def retry(payload, nr):
        """Runs in the worker: backoff + retry, without holding up the main loop."""
        last: Exception | None = None
        for k, pause in enumerate(_LLM_RETRY_PAUSES, 1):
            if stop.wait(pause):
                raise RuntimeError("stopped")
            try:
                result = client.refine_batch(payload)
                log.info("stage 2: batch %d/%d succeeded on retry %d", nr, total, k)
                return result
            except Exception as ex:
                last = ex
                log.warning("stage 2: batch %d/%d retry %d/%d failed (%s)",
                            nr, total, k, len(_LLM_RETRY_PAUSES), ex)
        raise last

    n_requests = 0
    in_retry = []  # (nr, chunk, future)
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm-retry")
    try:
        for i in range(0, len(to_refine), batch):
            chunk = to_refine[i:i + batch]
            payload = []
            for e in chunk:
                slug = e["uid"].replace(":", "_")
                path = Path(texts_dir) / f"{slug}.txt"
                text = path.read_text(encoding="utf-8") if path.exists() else ""
                cv_path = Path(texts_dir) / f"{slug}.cv.txt"
                cv = cv_path.read_text(encoding="utf-8") if cv_path.exists() else ""
                record = {k: e[k] for k in RECORD_FIELDS if k in e}
                payload.append({"id": e["uid"], "text": text, "cv": cv, "record": record})
            n_requests += 1
            try:
                result = client.refine_batch(payload)
            except Exception as ex:
                log.warning("stage 2: batch %d/%d failed (%s) — the worker retries it, "
                            "moving on", n_requests, total, ex)
                in_retry.append((n_requests, chunk, worker.submit(retry, payload, n_requests)))
                continue
            apply(chunk, result)
            log.info("stage 2: batch %d/%d sent", n_requests, total)

        for nr, chunk, future in in_retry:  # wait for the worker
            try:
                apply(chunk, future.result())
            except Exception as ex:
                log.warning("stage 2: batch %d/%d abandoned (%s) — they stay mechanical",
                            nr, total, ex)
                failed.update(e["uid"] for e in chunk)
    finally:
        stop.set()  # on interrupt, the worker stops sleeping/retrying
        worker.shutdown(wait=True)
    return n_requests, failed


def _full_member(fetcher, entry: dict, bio: dict | None, texts_dir=None,
                 logo_urls: dict | None = None) -> dict:
    from scrapers.cdep import cv_contacts, cv_text, parse_cv, parse_profile

    profile = None
    last: Exception | None = None
    for pause in (0, *_REFETCH_PAUSES):
        if pause:
            log.warning("waiting %ds before refetch (rate limit?)", pause)
            time.sleep(pause)
        html = fetcher.get(entry["profil_url"]).text
        try:
            profile = parse_profile(html)
            break
        except ValueError as e:
            # ORDS rate-limits in bursts near the end of the build and
            # serves an HTTP-200 placeholder page; an instant refetch gets
            # the same thing, so back off properly before retrying
            last = e
            body = " ".join(html.split())[:400]
            log.warning("invalid profile for %s (%s) — response body: %r",
                        entry["nume_complet"], e, body)
    if profile is None:
        raise last
    cv = None
    cvt = ""
    if profile["cv_url"]:
        # the CV is optional enrichment; some CV pages 555 server-side
        # (e.g. Țepeluș, sept 2026) — log and publish the member without
        # a CV that day instead of aborting the whole build
        try:
            cv_html = fetcher.get(profile["cv_url"]).text
            cv = parse_cv(cv_html)
            # for the LLM stage: CV header + the contacts found in it, in context
            cvt = cv_contacts(cv_text(cv_html))
        except Exception as e:
            log.warning("CV unreachable for %s (%s) — publishing without the CV",
                        entry["nume_complet"], e)
            profile["cv_url"] = None

    entity = assemble_member(entry, profile, cv, bio, cv_text=cvt)
    entity["_rafinare"] = None  # filled by stage 2 (refine_stage2)

    # collect party/organization logo URLs for the logo manifest (built once
    # after the scrape); {formation -> cdep /aleg/ URL}
    if logo_urls is not None:
        logo_urls.update(profile.get("logo_formatiuni", {}))

    # park the full profile text in a tmp file for the batched LLM stage 2
    # (cleaned at end of scrape; also handy for debugging a bad extraction)
    if texts_dir is not None:
        from pathlib import Path

        slug = entity["uid"].replace(":", "_")
        (Path(texts_dir) / f"{slug}.txt").write_text(
            profile.get("text_profil", ""), encoding="utf-8")
        (Path(texts_dir) / f"{slug}.cv.txt").write_text(cvt, encoding="utf-8")
    return entity


# formations with a manufactured logo bundled in scrapers/assets/ (no cdep
# logo). {formation -> filename}; copied into out/sigle/ during the build so
# the manifest reference is valid even on a fresh checkout (data is generated).
_MANUAL_LOGOS = {"Indep.": "indep.svg"}


def write_logos(logo_urls: dict, out_dir, fetcher) -> int:
    """Download party/organization logos into out_dir/sigle/ and write a
    manifest {formation -> path}. Cached: an already-present file isn't
    re-downloaded. Bundled manual logos (Indep.) are added to the manifest."""
    import json
    import shutil
    from pathlib import Path

    out = Path(out_dir) / "sigle"
    out.mkdir(parents=True, exist_ok=True)
    # start from the existing manifest so a partial run (--continue re-scrapes
    # only some members, so logo_urls covers only those) adds to the full set
    # instead of clobbering it. Former-party logos are worth keeping anyway.
    manifest: dict = {}
    existing = out / "manifest.json"
    if existing.exists():
        try:
            manifest = json.loads(existing.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    # bundled manual logos: copy the asset into out/sigle/ and list it
    assets = Path(__file__).parent / "assets"
    for name, fname in _MANUAL_LOGOS.items():
        dst = out / fname
        if not dst.exists():
            shutil.copy(assets / fname, dst)
        manifest[name] = f"sigle/{fname}"
    for name, url in sorted(logo_urls.items()):
        fname = url.rsplit("/", 1)[-1]  # e.g. psd2016.jpg
        path = out / fname
        if not path.exists():
            try:
                path.write_bytes(fetcher.get(url).content)
            except Exception as e:
                log.warning("logo unreachable %s (%s)", url, e)
                continue
        manifest[name] = f"sigle/{fname}"
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return len(manifest)


def _load_previous(out_dir) -> dict:
    """Previously published entities keyed by uid — the LLM refinement cache."""
    import json
    from pathlib import Path

    previous: dict = {}
    for f in (Path(out_dir) / "parlamentari").glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for m in data.get("deputati", []) + data.get("senatori", []):
            if "uid" in m:
                previous[m["uid"]] = m
    return previous


def _member_path(run_dir, uid: str):
    from pathlib import Path

    return Path(run_dir) / "membri" / (uid.replace(":", "_") + ".json")


def _persist_member(run_dir, entity: dict) -> None:
    """Write the (mechanical) entity to disk as soon as it is scraped, so an
    interrupt loses no work and `--continue` resumes from the individual member
    (not from zero)."""
    import json

    path = _member_path(run_dir, entity["uid"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entity, ensure_ascii=False), encoding="utf-8")


def _load_member(run_dir, uid: str) -> dict:
    import json

    return json.loads(_member_path(run_dir, uid).read_text(encoding="utf-8"))


def _fetch_cdep_list(fetcher, url, robust: bool):
    """Fetch + parse a cdep chamber list. Under load cdep serves an HTTP-200
    placeholder that parses to zero members (an empty chamber is never real).
    The automated daily/continue run retries with backoff; `--all` is a manual
    force that fails fast — you just rerun it."""
    from scrapers.cdep import parse_list

    const = parse_list(fetcher.get(url).text)
    if not robust:
        return const
    for pause in _REFETCH_PAUSES:
        if sum(len(c["deputati"]) for c in const) > 0:
            return const
        log.warning("empty cdep list (%s) — waiting %ds and retrying", url, pause)
        time.sleep(pause)
        const = parse_list(fetcher.get(url).text)
    return const


def run(fetcher, out_dir, leg: int = 2024, client="auto",
        mode: str = "daily", run_dir="run") -> dict:
    """Full build: fetch -> parse -> merge -> refine (LLM) -> validate -> write.

    `mode` controls the scope, tracked via a per-day receipt in run/:
      - "daily" (default): scrape everyone; stage2 uses the hash cache to skip
        members whose profile is unchanged. Writes a fresh receipt.
      - "continue": resume today's receipt — re-fetch and re-refine ONLY the
        members whose stages didn't pass (the rest are reused from the last
        published JSON, no fetch). Bumps `attempts`.
      - "all": force everyone through stage2 too (ignore the hash cache).

    Any failure (fetch, parse, mapping, validation) raises and aborts; the
    previously published JSONs stay live. Returns the run report:
    {"constituencies": [...], "incomplete": [uid, ...]}.

    `client` is the LLM client for stage 2; "auto" builds one from the env
    if a key is present, None disables refinement (still a valid build).
    """
    import datetime
    import json
    from pathlib import Path

    from scrapers import receipt as R
    from scrapers.constituencies import CONSTITUENCIES
    from scrapers.mapping import map_senators
    from scrapers.senat import (extract_postback_fields, parse_biography,
                                parse_senator_list)

    if client == "auto":
        from scrapers.llm import LLMClient

        c = LLMClient()
        client = c if c.api_key else None
        log.info("stage 2 LLM: %s", "active" if client else "disabled (no API key)")

    today = datetime.date.today().isoformat()
    base = _load_previous(out_dir)  # last published entities, by uid

    if mode == "continue":
        rec = R.load(run_dir)
        if not rec or rec.get("data") != today:
            log.warning("continue: no receipt for today (%s) — nothing to continue", today)
            return {"constituencies": [], "incomplete": []}
        rec["attempts"] = rec.get("attempts", 1) + 1
        to_redo = R.incomplete(rec)
        log.info("continue: attempt %d — %d members scraped but without stage 2; "
                 "the ones not scraped yet are fetched now", rec["attempts"], len(to_redo))
    elif mode == "all":
        rec = None  # force-everything escape hatch — ignores + writes no receipt
        to_redo = None
    else:  # daily
        rec = R.new(today)
        to_redo = None  # None = do everyone

    # stage2 cache: "all" forces everyone; "continue" excludes the members it's
    # redoing (so they miss cache and get re-refined); "daily" uses the full cache
    if mode == "all":
        previous = {}
    elif mode == "continue":
        previous = {u: v for u, v in base.items() if u not in to_redo}
    else:
        previous = base

    # per-member store in run/ (persistent, NOT tmp): the texts for the LLM + the
    # logos. Not cleaned on interrupt -> what was scraped stays, `--continue` resumes.
    texts_dir = Path(run_dir) / "texte"
    texts_dir.mkdir(parents=True, exist_ok=True)
    logos_path = Path(run_dir) / "logos.json"
    logo_urls: dict = (json.loads(logos_path.read_text(encoding="utf-8"))
                       if mode == "continue" and logos_path.exists() else {})

    robust = mode != "all"  # daily/continue self-heal on empty lists; --all fails fast
    log.info("phase 1/4: the lists")
    dep_list = _fetch_cdep_list(fetcher, LIST_URL.format(leg=leg), robust)
    sen_list = _fetch_cdep_list(fetcher, LIST_URL.format(leg=leg) + "&cam=1", robust)
    senat_ro = parse_senator_list(fetcher.get(SENAT_LIST_URL).text)
    n_dep = sum(len(c["deputati"]) for c in dep_list)
    n_sen = sum(len(c["deputati"]) for c in sen_list)
    log.info("lists: %d deputies, %d senators (cdep), %d senators (senat.ro)",
             n_dep, n_sen, len(senat_ro))
    guid_for_idm = map_senators(sen_list, senat_ro)
    log.info("senat.ro mapping: %d/%d", len(guid_for_idm), n_sen)
    progress = {"done": 0, "total": n_dep + n_sen}

    dep_by_const = {c["nr"]: c["deputati"] for c in dep_list}
    sen_by_const = {c["nr"]: c["deputati"] for c in sen_list}

    def _tick(full_name):
        progress["done"] += 1
        if progress["done"] % 25 == 0 or progress["done"] == progress["total"]:
            log.info("members: %d/%d (%s)", progress["done"], progress["total"], full_name)

    def _uid_of(e):
        m = re.search(r"cam=(\d+)", e["profil_url"])
        return f"{m.group(1) if m else '?'}:{e['idm']}"

    def _resume(e):
        """On continue: skip fetch for a member already scraped (in run/membri)."""
        return mode == "continue" and _member_path(run_dir, _uid_of(e)).exists()

    def _after_scrape(ent):
        # incremental persistence: entity + logos + receipt, right away, so an
        # interrupt loses nothing (no cleanup)
        _persist_member(run_dir, ent)
        logos_path.write_text(json.dumps(logo_urls, ensure_ascii=False), encoding="utf-8")
        if rec is not None:
            R.mark(rec, ent["uid"], s1=True)
            R.save(run_dir, rec)

    log.info("phase 2/5: mechanical scrape (profiles + CVs + biographies)")
    constituencies = []
    for const in CONSTITUENCIES:
        deputies = []
        for e in dep_by_const.get(const["nr"], []):
            if _resume(e):
                deputies.append(_load_member(run_dir, _uid_of(e)))
                _tick(e["nume_complet"])
                continue
            try:
                ent = _full_member(
                    fetcher, e, bio=None, texts_dir=texts_dir, logo_urls=logo_urls)
            except Exception:
                log.error("failed on deputy %s (%s)", e["nume_complet"], e["profil_url"])
                raise
            deputies.append(ent)
            _after_scrape(ent)
            _tick(e["nume_complet"])
        senators = []
        for e in sen_by_const.get(const["nr"], []):
            if _resume(e):
                senators.append(_load_member(run_dir, _uid_of(e)))
                _tick(e["nume_complet"])
                continue
            try:
                page_url = SENAT_PAGE_URL.format(guid=guid_for_idm[e["idm"]])
                fields = extract_postback_fields(fetcher.get(page_url).text)
                bio = parse_biography(fetcher.post(page_url, data=fields).text)
                ent = _full_member(
                    fetcher, e, bio=bio, texts_dir=texts_dir, logo_urls=logo_urls)
            except Exception:
                log.error("failed on senator %s (%s)", e["nume_complet"], e["profil_url"])
                raise
            senators.append(ent)
            _after_scrape(ent)
            _tick(e["nume_complet"])
        constituencies.append({**const, "deputati": deputies, "senatori": senators})

    log.info("phase 3/5: LLM refinement (batch)")
    n_requests, failed = refine_stage2(constituencies, texts_dir, client, previous)
    log.info("stage 2: %d LLM requests (%d failed)", n_requests, len(failed))

    # stage2 done for everyone whose batch didn't fail (cache hits + successes)
    if rec is not None:
        for m in (x for c in constituencies for x in c["deputati"] + c["senatori"]):
            R.mark(rec, m["uid"], s2=(m["uid"] not in failed))

    # phones: one place, at the end — any source (mechanical, LLM, cache) ->
    # valid E.164, deduplicated; what is not a valid number is dropped
    from scrapers import phones

    for m in (x for c in constituencies for x in c["deputati"] + c["senatori"]):
        m["contacts"]["numbers"] = phones.normalize(
            m["contacts"]["numbers"], who=f"{m['prenume']} {m['nume']}")

    # websites: reachability check on every build; a site that does not answer
    # is not published (it stays in the cache — if it comes back, it reappears
    # on the next build)
    for m in (x for c in constituencies for x in c["deputati"] + c["senatori"]):
        site = m["contacts"]["website"]
        if site and not links.is_reachable(site):
            log.warning("website unreachable, dropped: %s (%s %s)", site, m["prenume"], m["nume"])
            m["contacts"]["website"] = None

    # validation (validate) is a SEPARATE step, up to the caller (__main__) —
    # run only builds + writes. The deploy is gated by validation anyway.
    log.info("phase 4/4: writing JSON + logos to %s", out_dir)
    write_json(
        constituencies,
        out_dir,
        meta={
            "legislatura": leg,
            "deputati": sum(len(c["deputati"]) for c in constituencies),
            "senatori": sum(len(c["senatori"]) for c in constituencies),
        },
    )
    n_logos = write_logos(logo_urls, out_dir, fetcher)
    log.info("logos: %d in the manifest", n_logos)

    if rec is not None:  # daily/continue track a receipt; --all does not
        R.save(run_dir, rec)
        missing = R.incomplete(rec)
    else:
        missing = set(failed)
    if missing:
        log.warning("INCOMPLETE: %d members without stage1+stage2 (run `scrape --continue`)",
                    len(missing))
    else:
        log.info("COMPLETE: all members passed stage1+stage2")
    return {"constituencies": constituencies, "incomplete": sorted(missing)}


def _coverage(members: list[dict]) -> dict:
    return {
        "total": len(members),
        "official_email": sum(1 for m in members if m["contacts"]["official_email"]),
        "offices": sum(1 for m in members if m["contacts"]["offices"]),
        "cv": sum(1 for m in members if m["cv_url"]),
        "photo": sum(1 for m in members if m["foto"]),
        "phone": sum(1 for m in members if m["contacts"]["numbers"]),
        "personal_email": sum(1 for m in members if m["contacts"]["other_emails"]),
    }


def report(constituencies: list[dict]) -> dict:
    return {
        "deputies": _coverage([d for c in constituencies for d in c["deputati"]]),
        "senators": _coverage([s for c in constituencies for s in c["senatori"]]),
    }
