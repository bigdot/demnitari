# Demnitari v1 — Design

**Status:** Implemented (v1)
**Date:** 2026-09-18
**Scope v1:** static site: you type your locality into a box with autocomplete, you
get the names and contact details of the members of parliament of your constituency
(deputies + senators). That's it — no other texts, notes or explanations in the UI.

## The problem

A citizen does not know who represents them in Parliament. The site answers:
"I live in <locality> — who are my deputies and senators and how do I contact them?"

Electoral note (context, NOT shown in the UI): since 2016 members of parliament are
elected on lists at county level — the constituency = the county, for both chambers.
There is no "deputy of an address"; the right answer for any address is the full
list of the constituency. The locality only serves to find the county.

## Architecture

**A single public GitHub repo** (`demnitari`): scrapers + frontend + workflow.

The data is NOT versioned in v1. A daily cron in Actions regenerates it on every
run, packs it into the build artifact and publishes it straight to GitHub Pages.
No data repo, no submodule, no `gh-pages` branch. `site/data/` = generated directory
(gitignored locally + in CI). The history of Parliament's membership = re-scrape,
not git log; the scrape is deterministic, hence reproducible.

```
CI (daily cron + manual dispatch), a single job:
  localities (SIRUTA) + scrape (cdep + senat.ro) ──> site/data/
    stage 1 mechanical (parse) ──> stage 2 LLM (Gemini: refines the contacts)
  ──> vite build (copies site/data into dist/data)
  ──> upload-pages-artifact ──> deploy-pages
  in-job retry (--continue, sleep 2 min, max 3) if an LLM batch fails (Gemini 503)
```

- The lookup is: county → one JSON per county (lazy client-side fetch).
- The data lives only in the current Pages deploy; it is not committed anywhere.
  Deploy = `GITHUB_TOKEN` + `permissions: pages: write, id-token: write`. No
  cross-repo token (there is no data repo any more).

## Two-stage pipeline

The mechanical parser does everything that is structured (names, groups, party
history, links, offices). But the "Biroul parlamentar" section + the CV are free
text that members decorate as they please (emoji, phone/site mixed into addresses).
Regexes don't catch every variant, so we hand that text to an LLM and validate the
output mechanically (**the model proposes, the code verifies**).

- **Stage 1 (mechanical, deterministic):** fetch + parse cdep/senat.ro → the entity
  with a contacts baseline. Zero network in tests (the parsers are pure HTML→data
  functions).
- **Stage 2 (LLM, Gemini):** corrects the record from the profile text + the CV
  text: the name (removes titles that slipped in), group/affiliation, the current
  party, and the contacts section (separates offices / phones / website, removes
  emoji, takes from the CV only the member's own contacts, not those of other
  institutions). OpenAI-compatible endpoint; model rotation on 429; batches of
  50/prompt.
  - **Cache:** `profile_text_hash` = sha256 over (profile text + CV text + the
    mechanical record). The refinement runs only if the hash changed since the
    previous publish. Members the LLM does not change get `_rafinare = {}` (not
    `null`) → cache hit next time, they are not re-sent for nothing.
  - **Mechanical validation:** the surname cannot change; the group only from the
    whitelist; the party ≠ the group name; emails with `@`; phones normalized to
    the international format `+40...` + dedup.

## Data

The data format (JSON field names, file and directory names) is Romanian; the code
is English.

### Sources (daily scrape)

- **cdep.ro** — both chambers ("Parlamentul României"): lists per constituency +
  profiles + CVs, for deputies (`cam=2`) and senators (`cam=1`). Only `www.`
  (non-www gives a 301). The logos of parties/organizations from `/aleg/`.
- **senat.ro** — only the senators' Biography (extra contact: phone, offices).
- **data.gov.ro** — the SIRUTA nomenclature (localitati.json).
- Constituencies: 41 counties + Bucharest (42) + Diaspora (43).

### Output (`site/data/`)

- `meta.json` — legislature, counts, date of the last scrape.
- `localitati.json` — autocomplete index from SIRUTA (~13.7k entries), with
  precomputed diacritics-free forms + `rang` (TIP) for ordering the search.
  Bucharest: sectors → constituency B. Diaspora: one special entry → DIA.
- `sigle/` — the downloaded logos (`sigle/<slug>.<ext>`) + `manifest.json`
  ({formation → path}) + `indep.svg` (manual "Ind." logo, bundled from
  `scrapers/assets/`, copied at build time). The manifest is built by **merge**
  (dedupe on name), so that a partial `--continue` does not empty it.
- `parlamentari/<COD>.json` — per constituency (`CJ.json`, `B.json`, `DIA.json`).
  Deputies and senators have THE SAME schema:
  ```json
  {
    "circumscriptie": {"cod": "CJ", "nume": "Cluj", "nr": 13},
    "actualizat": "2026-09-18",
    "deputati": [ <parlamentar> ],
    "senatori":  [ <parlamentar> ]
  }
  ```
  The `<parlamentar>` schema:
  ```json
  {
    "uid": "2:106",
    "idm": 106,
    "nume": "FIFOR",
    "prenume": "Mihai-Viorel",
    "afiliat": true,
    "afiliere": "afiliat | null",
    "grup": "PSD",
    "grup_long": "Grupul parlamentar al PSD",
    "grupuri_parlamentare_precedente": {"2024-12_2026-06": "SOS România"},
    "partid": "PSD | Indep. | null",
    "partid_long": "Partidul Social Democrat | Indep. | null",
    "partid_mandat": "POT",
    "partide_precedente": {"2024-12_2025-05": "Partidul Oamenilor Tineri"},
    "organizatie": "... | null (minorities only, art. 62 of the Constitution)",
    "foto": "https://www.cdep.ro/parlamentari/l2024/....JPG",
    "profil_url": "https://www.cdep.ro/ords/pls/parlam/structura2015.mp?idm=...",
    "cv_url": "string | null (only those with a published CV)",
    "contacts": {
      "official_email": "...@cdep.ro / ...@senat.ro | null",
      "other_emails": ["personal email from the CV (@yahoo, @gmail...)"],
      "offices": ["the addresses of the local parliamentary offices"],
      "numbers": ["+40..."],
      "socials": [{"facebook": "url"}, {"instagram": "..."}],
      "website": "... | null"
    },
    "profile_text_hash": "sha256 — the cache key for stage 2",
    "_rafinare": "{the LLM corrections} | {} (clean) | null (not refined)"
  }
  ```
  Conventions:
  - `uid` = `"cam:idm"` (cam=2 deputies, cam=1 senators); idm is NOT globally unique.
  - **Group vs party = distinct dimensions** (someone can be in the PSD group but
    with the PUSL party). Short form (`grup`/`partid`) + long form (`_long`).
  - `partid_mandat` = the party they won the mandate with (the first formation in
    the history); shown highlighted when it differs from the current party
    (party switching).
  - No party and no organization = independent → `partid = "Indep."`. Minority MPs
    have `organizatie` (not a party).
  - The history periods are normalized to `YYYY-MM_YYYY-MM` ("iun. 2026" → "2026-06").
  - Fields without data stay null / empty list — we don't invent.

### Sources per field (summary; the parsing details = comments in the code)

  - **The list per constituency** (`structura2015.de?leg=...&par=C[&cam=1]`, 1 req/chamber):
    the grouping per constituency, name, current group (+ affiliated marker),
    @cdep.ro email (deputies), social links, profil_url.
  - **The cdep.ro profile** (1 req/member): surname/given name, party + group with
    history and periods, organization (minority MPs), photo, offices, cv_url, the
    formations' logos. `text_profil` = only the relevant sections (not the whole
    page — no volatile activity, otherwise the cache breaks daily).
  - **The cdep.ro CV** (1 req/member with a CV): personal email + social,
    mechanically; the raw CV text goes to stage 2 (extra phones/emails).
  - **The senat.ro biography** (2 req/senator: GET page + POST "Biografie" postback):
    @senat.ro email, phone, offices — senators only. cdep↔senat mapping on the
    normalized name, validated 1:1 at build time.

  Budget: ~1025 requests/run at ~1 req/sec ≈ 10–12 min. The raw HTML snapshots are
  NOT committed.

### Robustness

- **Stage 1 or validation failed** (broken fetch/parse, or suspicious data: < 250
  deputies, < 100 senators, a county with 0 members) → the build **fails**, no new
  artifact is uploaded, the previous Pages deploy stays live. No partial mechanical
  data is published.
- **Empty cdep list** (HTTP 200 placeholder under load) → retry with backoff on
  daily/continue; `--all` fails fast (you re-run it manually).
- **Partial stage 2** (a Gemini 503 batch) → the failed members keep the mechanical
  baseline (still valid) and get published; the in-job retry (`--continue`) picks
  them up. A failure is NOT cached, so it is retried.
- The receipt (`run/receipt.json`, ephemeral) tracks stage1/stage2 per member for
  resuming; exit code 2 = published but incomplete.

## Components

### 1. Scrapers (`scrapers/`, Python, uv + pyproject)

- `cdep.py`, `senat.py`, `mapping.py` — fetch + parse (requests + BeautifulSoup/lxml).
- `llm.py` — stage 2 (OpenAI-compatible client, prompt, validation, phone normalization).
- `build.py` — orchestration: stage 1 + stage 2 + validation + writing JSON + logos.
- `localities.py` — SIRUTA → localitati.json.
- Modes (`python -m scrapers [--continue|--all]`, exposed through `just scrape`):
  - **daily** (default) — scrape everything, cache on stage 2, fresh receipt.
  - **--continue** — resumes only the incomplete ones from the receipt (the rest
    reused from the previous publish, no fetch); fast.
  - **--all** — forces everything through stage 2 (ignores the cache); does not
    touch the receipt.

### 2. Frontend (`site/`, Svelte 5 + Vite, no SvelteKit, no router)

- One screen, one search box with autocomplete on localities (diacritics-insensitive;
  searches `localitati.json`, loaded at start). On selection: fetch the county's
  `parlamentari/<COD>.json` → cards for Deputies, then Senators.
- Card: name + photo, the logos (current one in color + the former parties in black
  and white), group, party (+ the mandate highlighted for party switchers /
  "independent" / organization for minority MPs), offices, **Email** (official + the
  others, mailto:), phones (tel:), links (website + social), link to the official
  profile.
- Data loaded through `fetch` of static JSON (not bundled); `base: './'` for Pages
  under `/demnitari/`. The selection lives in the URL hash (`#55268` = SIRUTA),
  shareable.
- Romanian UI, mobile-first, no UI libraries; hand-written CSS.

### 3. CI (`.github/workflows/deploy.yml`)

- Daily cron (~06:00 RO time) + `workflow_dispatch`. A single job:
  checkout → setup uv + node → localities + scrape (with in-job retry) → vite build →
  upload-pages-artifact → deploy-pages.
- Secret: `GEMINI_API_KEY`. Permissions: `pages: write`, `id-token: write`. No
  cross-repo token, no submodule.

## Testing

- pytest on the parsers + the build with local HTML fixtures (no network in tests).
- Validation of the robustness rules (counts, empty counties) + validation of the
  LLM output.
- Frontend: smoke — the build passes.
