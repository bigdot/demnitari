# AGENTS.md

Guide for agents working in this repo. Full design: `docs/SPEC_V1.md`.

**Language: English** — chat, docs, comments, identifiers, module and test names,
log and error messages. **The data format stays Romanian** — keep it as it is:
JSON field names (`nume`, `partid`, `deputati`, `birouri`, `_rafinare`, …), data
file and directory names (`parlamentari/`, `sigle/`, `localitati.json`,
`run/membri`), the LLM prompt + schema in `llm.py`, the UI text, the test
fixtures. Renaming any of those breaks the published data, the CI data cache and
the stage 2 cache (`profile_text_hash`).

## What it is

**demnitari** — civic site: type your locality into a box, get the members of
parliament for your constituency (deputies + senators) with contact data.
That's it.

Static site (Svelte + Vite) + Python scrapers + one GitHub Actions workflow that
scrapes weekly and publishes to GitHub Pages. **A single repo**; the data is NOT
versioned — it is regenerated on every run and packaged into the deploy.

## Layout

- `scrapers/` — Python (uv + pyproject). `cdep.py`/`senat.py`/`mapping.py` (fetch +
  parse), `llm.py` (LLM refinement, stage 2), `build.py` (orchestration),
  `emails.py`/`phones.py`/`links.py` (contact validation + normalization),
  `receipt.py` (run state), `localities.py` (SIRUTA), `constituencies.py`,
  `harvest_logos.py`, `fetch.py`, `assets/indep.svg`.
- `site/` — Svelte 5 frontend (runes) + Vite, no SvelteKit. `src/App.svelte`,
  `Card.svelte`, `SearchBox.svelte`.
- `tests/` — pytest with local HTML fixtures (no network). `fixtures/`.
- `site/data/` — **generated** (gitignored). Don't commit it.

## Commands

```sh
just scrape              # daily-mode scrape (stage 1 mechanical + stage 2 LLM) -> site/data
just scrape --continue   # resume only the incomplete members from run/receipt.json
just scrape --all        # force everything through the LLM (ignore the cache)
just fetch-addresses     # regenerate site/data/localitati.json (SIRUTA)
just serve               # Vite dev server (cd site && npm run dev)
just test                # the tests (pytest, fast, offline)
cd site && npm run build # production build -> dist/ (also copies site/data)
```

`GEMINI_API_KEY` comes from the environment (local: `~/.profile`; CI: secret).
**Don't print secrets.** Without the key, the build runs without stage 2
(mechanical only).

## Two-stage pipeline

- **Stage 1, mechanical** (deterministic): parse cdep/senat → the entity with
  contacts. The parsers are pure HTML→data functions; fetching is separate
  (testable offline).
- **Stage 2, LLM** (Gemini): refines the contacts + name/group/party from the
  profile text + CV. **The model proposes, the code verifies** — all LLM output
  is validated mechanically (`_validate`). Cached on `profile_text_hash`; runs
  only on change.

Principle: if the LLM gets it wrong, **fix the context** (curate what you give
it / complete the record), do NOT take responsibilities out of the prompt.

## Conventions & gotchas

- **cdep.ro only with `www.`** (non-www returns 301).
- `uid = "cam:idm"` (cam=2 deputies, cam=1 senators); `idm` is NOT globally unique.
- **Group ≠ party** (distinct dimensions). No party → `partid="Indep."`;
  minority members have `organizatie`, not a party. `partid_mandat` = the party
  they were elected with.
- `contacts` = a single object: `official_email`, `other_emails[]`, `offices[]`,
  `numbers[]` (format `+40...`), `socials[]`, `website`.
- `text_profil` = only the relevant sections (no volatile activity — otherwise
  the cache breaks daily).
- `_rafinare`: `{corrections}` / `{}` (clean, but cacheable) / `null` (not refined).
- Receipt (`run/receipt.json`, ephemeral): stage1/stage2 per member; `--continue`
  reads it. Exit code 2 = published but incomplete.
- Edit with Edit/Write, not with `sed`. Don't commit (the User makes the commits).

## Tests

pytest with HTML fixtures in `tests/fixtures/` — zero network.
