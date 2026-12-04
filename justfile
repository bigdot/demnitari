# demnitari — daily data build + frontend

# writes site/data/parlamentari/*.json + meta.json (~17 min, ~1000 requests at 1/sec)
# `just scrape` = daily; `just scrape --continue` = resume the day's partial run;
# `just scrape --all` = force everything (ignore the cache). The receipt lives in run/.
scrape *args:
    uv run python -m scrapers {{args}}

# builds site/data/localitati.json from the SIRUTA nomenclature
fetch-addresses:
    uv run python -m scrapers.localities

# runs the tests (pytest, offline with fixtures)
test *args:
    uv run pytest {{args}}

# deletes the scrape state (run/) + the generated data; keeps localitati.json (versioned)
clean:
    rm -rf run/ site/data/parlamentari site/data/sigle site/data/meta.json

# dev server for the frontend (Vite)
serve:
    cd site && npm run dev
