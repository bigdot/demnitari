import json
from pathlib import Path

import pytest

import scrapers.build as build
from scrapers import receipt as R
from scrapers.build import run, validate

FIXTURES = Path(__file__).parent / "fixtures"
_real_fetch_list = build._fetch_cdep_list


@pytest.fixture(autouse=True)
def _run_in_tmp(tmp_path, monkeypatch):
    # run writes to run/ (relative) — move the cwd to tmp so it does not touch the repo's ./run
    monkeypatch.chdir(tmp_path)
    # no network in tests: the websites' reachability check answers "yes"
    monkeypatch.setattr(build.links, "is_reachable", lambda url: True)


class _Resp:
    def __init__(self, text):
        self.text = text


class _FetcherFixture:
    """Serves the local fixtures: the real lists + the same sample pages for
    any profile/CV/biography."""

    def get(self, url, **kw):
        if "par=C" in url and "cam=1" in url:
            return _Resp((FIXTURES / "cdep_par_c_senat.html").read_text(errors="replace"))
        if "par=C" in url:
            return _Resp((FIXTURES / "cdep_par_c.html").read_text(errors="replace"))
        if "FisaSenatori.aspx" in url:
            return _Resp((FIXTURES / "senat_lista.html").read_text(errors="replace"))
        if "FisaSenator.aspx" in url:
            return _Resp((FIXTURES / "senat_fisa_dobra.html").read_text(errors="replace"))
        if "pag=0" in url:
            return _Resp((FIXTURES / "cv_fifor.html").read_text(errors="replace"))
        if "structura2015.mp" in url:
            return _Resp((FIXTURES / "profil_fifor.html").read_text(errors="replace"))
        raise AssertionError(f"unexpected URL: {url}")

    def post(self, url, data, **kw):
        assert "FisaSenator.aspx" in url
        return _Resp((FIXTURES / "senat_biografie_dobra.html").read_text(errors="replace"))


def pick_5_members(const_list, n=5):
    """The first n members of the parsed list (the other constituencies stay empty)."""
    left = n
    out = []
    for c in const_list:
        keep = c["deputati"][:max(left, 0)]
        left -= len(keep)
        out.append({**c, "deputati": keep})
    return out


def patch_pick_5_members(monkeypatch):
    """`run` builds 5 deputies + 5 senators instead of 464. The parsing of
    lists/profiles is tested in test_cdep_*; here we only test the flow."""
    monkeypatch.setattr(build, "_fetch_cdep_list",
                        lambda f, u, r: pick_5_members(_real_fetch_list(f, u, r)))


def n_batches(members=10):
    """How many LLM requests `members` members make at the current batch size."""
    return -(-members // build.LLM_BATCH)


def first_deputy(out_dir):
    for f in sorted((out_dir / "parlamentari").glob("*.json")):
        d = json.loads(f.read_text())
        if d["deputati"]:
            return d["deputati"][0]
    raise AssertionError("no deputy written")


# --- the only test with the full lists (464): the end-to-end merge + the validation ---

def test_run_end_to_end(tmp_path):
    result = run(_FetcherFixture(), tmp_path, leg=2024)
    validate(result["constituencies"])  # a step separate from the build; passes on full data

    files = sorted(p.name for p in (tmp_path / "parlamentari").glob("*.json"))
    assert len(files) == 43

    cj = json.loads((tmp_path / "parlamentari" / "CJ.json").read_text())
    assert cj["circumscriptie"] == {"cod": "CJ", "nume": "Cluj", "nr": 13}
    assert len(cj["deputati"]) == 10
    assert len(cj["senatori"]) == 4
    # list + profile merge: the short group from the list, the history from the profile
    d = cj["deputati"][0]
    assert "grup" in d and "grup_long" in d and "partide_precedente" in d
    # senat.ro bio merge: the phone from the biography, normalized to E.164 at the end
    assert cj["senatori"][0]["contacts"]["numbers"] == ["+40791650126"]

    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["deputati"] == 330
    assert meta["senatori"] == 134


# --- the rest: 5+5 members ---

class _CountingClient:
    """Fake LLM client: counts the batches and corrects everyone."""

    def __init__(self):
        self.requests = 0

    def refine_batch(self, members):
        self.requests += 1
        return {str(m["id"]): {"contacts": {"offices": ["Birou rafinat LLM"]}}
                for m in members}


class _CapturingClient:
    """Fake LLM client: remembers what it was sent; answers {} (checked, clean)
    for every id, as the prompt asks."""

    def __init__(self):
        self.payloads = []

    def refine_batch(self, members):
        self.payloads.extend(members)
        return {str(m["id"]): {} for m in members}


class _SkipsOneIdClient:
    """The model 'forgets' the first id of the batch (does not return it at all)."""

    def refine_batch(self, members):
        return {str(m["id"]): {} for m in members[1:]}


class _WebsiteClient:
    """Fake LLM client: finds a website for every member."""

    def refine_batch(self, members):
        return {str(m["id"]): {"contacts": {"website": f"https://site-{i}.ro"}}
                for i, m in enumerate(members)}


def test_unreachable_website_is_not_published(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    monkeypatch.setattr(build.links, "is_reachable", lambda url: url != "https://site-0.ro")
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=_WebsiteClient())
    sites = [m["contacts"]["website"]
             for c in result["constituencies"] for m in c["deputati"] + c["senatori"]]
    assert "https://site-0.ro" not in sites
    assert "https://site-1.ro" in sites
    # the cache keeps what the model said: it is re-checked on the next build
    refinements = [m["_rafinare"]["contacts"]["website"]
                   for c in result["constituencies"] for m in c["deputati"] + c["senatori"]]
    assert "https://site-0.ro" in refinements


def test_id_skipped_by_the_model_is_not_clean_but_to_be_redone(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=_SkipsOneIdClient())
    skipped = n_batches()  # one from each batch; the rest are {} = clean
    assert len(result["incomplete"]) == skipped
    everyone = {m["uid"]: m for c in result["constituencies"] for m in c["deputati"] + c["senatori"]}
    for uid in result["incomplete"]:
        assert everyone[uid]["_rafinare"] is None  # uncached -> redone next time
    assert sum(1 for m in everyone.values() if m["_rafinare"] == {}) == 10 - skipped


def test_llm_one_batch_the_first_time_and_cache_the_second(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    c1 = _CountingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c1)
    assert c1.requests == n_batches()  # in batches, not one request per member
    d = first_deputy(tmp_path)
    assert d["contacts"]["offices"] == ["Birou rafinat LLM"]
    assert d["profile_text_hash"]

    # the second run: same hashes in the previous publish -> zero LLM
    c2 = _CountingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c2)
    assert c2.requests == 0
    assert first_deputy(tmp_path)["contacts"]["offices"] == ["Birou rafinat LLM"]


def test_clean_member_is_a_cache_hit_the_second_time(tmp_path, monkeypatch):
    # the members the LLM does not change get _rafinare={} (not None), otherwise
    # they would be re-sent on every run
    patch_pick_5_members(monkeypatch)
    c1 = _CapturingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c1)
    assert len(c1.payloads) == 10
    assert first_deputy(tmp_path)["_rafinare"] == {}

    c2 = _CapturingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c2)
    assert c2.payloads == []


def test_llm_receives_the_cv_text(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    c = _CapturingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c)
    assert any("mfifor@yahoo.com" in (m.get("cv") or "") for m in c.payloads)


def test_deleted_json_redoes_everything(tmp_path, monkeypatch):
    # without a previous publish there is no cache -> everyone to the LLM again
    import shutil

    patch_pick_5_members(monkeypatch)
    run(_FetcherFixture(), tmp_path, leg=2024, client=_CountingClient())
    shutil.rmtree(tmp_path / "parlamentari")
    c2 = _CountingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c2)
    assert c2.requests == n_batches()


def test_without_a_client_the_build_runs_without_refinement(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    run(_FetcherFixture(), tmp_path, leg=2024, client=None)
    assert first_deputy(tmp_path)["_rafinare"] is None


class _BrokenCvFetcher(_FetcherFixture):
    """The CVs give HTTP 555 (the real Tepelus case, Sept 2026)."""

    def get(self, url, **kw):
        if "pag=0" in url:
            raise RuntimeError("555 Server Error")
        return super().get(url, **kw)


def test_broken_cv_does_not_kill_the_build(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    run(_BrokenCvFetcher(), tmp_path, leg=2024, client=None)
    d = first_deputy(tmp_path)
    assert d["cv_url"] is None  # we don't send users to the 555 page
    assert d["contacts"]["other_emails"] == []


class _TransientProfileFetcher(_FetcherFixture):
    """The first fetch of every profile returns the empty page (200 with no
    content — the real case from 16 Sept 2026), the second the good page."""

    def __init__(self):
        self.failed = set()

    def get(self, url, **kw):
        if "structura2015.mp" in url and "pag=0" not in url and url not in self.failed:
            self.failed.add(url)
            return _Resp("<html><body>gol</body></html>")
        return super().get(url, **kw)


def test_transient_invalid_profile_is_retried(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    monkeypatch.setattr("scrapers.build._REFETCH_PAUSES", (0,))
    run(_TransientProfileFetcher(), tmp_path, leg=2024, client=None)
    assert first_deputy(tmp_path)["nume"] == "FIFOR"


# --- modes + persistence in run/ ---

def test_daily_persists_everything_in_run(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=_CountingClient())
    assert result["incomplete"] == []
    rec = R.load("run")
    assert len(rec["membri"]) == 10 and R.is_complete(rec)
    # what was scraped stays on disk (no cleanup): entities + texts for the LLM
    assert len(list(Path("run/membri").glob("*.json"))) == 10
    assert list(Path("run/texte").glob("*.txt"))


class _ProfileCountingFetcher(_FetcherFixture):
    def __init__(self):
        self.profiles = 0

    def get(self, url, **kw):
        if "structura2015.mp" in url and "pag=0" not in url:
            self.profiles += 1
        return super().get(url, **kw)


def test_continue_resumes_from_the_individual_member(tmp_path, monkeypatch):
    # an interrupted scrape: 2 members were never fetched. --continue fetches
    # only them; the rest come from run/membri. The list is fetched anyway.
    patch_pick_5_members(monkeypatch)
    run(_FetcherFixture(), tmp_path, leg=2024, client=_CountingClient())
    for f in sorted(Path("run/membri").glob("*.json"))[:2]:
        f.unlink()

    fetcher = _ProfileCountingFetcher()
    result = run(fetcher, tmp_path, leg=2024, client=_CountingClient(), mode="continue")
    assert fetcher.profiles == 2
    assert sum(len(c["deputati"]) + len(c["senatori"]) for c in result["constituencies"]) == 10
    assert R.load("run")["attempts"] == 2


def test_continue_resends_only_the_failed_ones_to_the_llm(tmp_path, monkeypatch):
    # stage 2 failed for 2 members (batch 503) -> --continue sends only them
    patch_pick_5_members(monkeypatch)
    run(_FetcherFixture(), tmp_path, leg=2024, client=_CountingClient())
    rec = R.load("run")
    uids = list(rec["membri"])[:2]
    for u in uids:
        R.mark(rec, u, s2=False)
    R.save("run", rec)

    cap = _CapturingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=cap, mode="continue")
    assert {m["id"] for m in cap.payloads} == set(uids)


def test_continue_without_a_receipt_does_nothing(tmp_path):
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=None, mode="continue")
    assert result == {"constituencies": [], "incomplete": []}


def test_all_forces_the_llm_and_writes_no_receipt(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    run(_FetcherFixture(), tmp_path, leg=2024, client=_CountingClient())
    c = _CountingClient()
    run(_FetcherFixture(), tmp_path, leg=2024, client=c, mode="all", run_dir="run_all")
    assert c.requests == n_batches()  # ignores the cache: everyone to the LLM again
    assert not Path("run_all/receipt.json").exists()


class _FailingClient:
    def __init__(self):
        self.calls = 0

    def refine_batch(self, members):
        self.calls += 1
        raise RuntimeError("503 Service Unavailable")


def test_batch_that_fails_for_good_ends_incomplete(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    monkeypatch.setattr(build, "_LLM_RETRY_PAUSES", (0, 0, 0))
    c = _FailingClient()
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=c)
    assert c.calls == n_batches() * 4  # per batch: 1 in the main loop + 3 in the worker
    assert len(result["incomplete"]) == 10  # published mechanical, but to be redone
    assert first_deputy(tmp_path)["_rafinare"] is None


class _FirstBatchFailsClient:
    """The first batch gives 503 on the first attempt; remembers the order of the calls."""

    def __init__(self):
        self.calls = []  # (thread, first uid of the batch)
        self.failed = False

    def refine_batch(self, members):
        import threading

        self.calls.append((threading.current_thread().name, members[0]["id"]))
        if not self.failed:
            self.failed = True
            raise RuntimeError("503 Service Unavailable")
        return {str(m["id"]): {"contacts": {"offices": ["Birou rafinat LLM"]}} for m in members}


def test_failed_batch_is_retried_by_the_worker_without_blocking(tmp_path, monkeypatch):
    patch_pick_5_members(monkeypatch)
    monkeypatch.setattr(build, "LLM_BATCH", 5)  # 10 members -> 2 batches
    monkeypatch.setattr(build, "_LLM_RETRY_PAUSES", (0.2,))
    c = _FirstBatchFailsClient()
    result = run(_FetcherFixture(), tmp_path, leg=2024, client=c)

    assert result["incomplete"] == []  # the failed batch was recovered
    threads = [t for t, _ in c.calls]
    # batch 1 (fails) and batch 2 from the main thread, the retry from the worker...
    assert threads[0] == threads[1] == "MainThread" and threads[2].startswith("llm-retry")
    # ...and batch 2 left BEFORE the retry (the main loop did not wait)
    assert c.calls[0][1] == c.calls[2][1] != c.calls[1][1]
    assert first_deputy(tmp_path)["contacts"]["offices"] == ["Birou rafinat LLM"]


def test_fetch_cdep_list_retries_on_empty(monkeypatch):
    monkeypatch.setattr("scrapers.build._REFETCH_PAUSES", (0, 0))
    good = (FIXTURES / "cdep_par_c.html").read_text(errors="replace")

    class F:
        def __init__(self):
            self.n = 0

        def get(self, url, **kw):
            self.n += 1
            return _Resp("<html></html>") if self.n == 1 else _Resp(good)

    f = F()
    const = build._fetch_cdep_list(f, "http://x", robust=True)
    assert sum(len(c["deputati"]) for c in const) > 0 and f.n == 2  # it retried
    f2 = F()
    const2 = build._fetch_cdep_list(f2, "http://x", robust=False)
    assert sum(len(c["deputati"]) for c in const2) == 0 and f2.n == 1  # --all does not retry
