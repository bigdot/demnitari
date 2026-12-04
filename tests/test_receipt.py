from scrapers import receipt as R


def test_new_has_the_base_structure():
    rec = R.new("2026-09-18")
    assert rec == {"data": "2026-09-18", "attempts": 1, "membri": {}}


def test_save_and_load_roundtrip(tmp_path):
    rec = R.new("2026-09-18")
    R.mark(rec, "2:106", s1=True, s2=True)
    R.save(tmp_path, rec)
    assert R.load(tmp_path) == rec


def test_load_missing_gives_none(tmp_path):
    assert R.load(tmp_path) is None


def test_save_creates_the_directory(tmp_path):
    # run/ may be missing — save creates it
    target = tmp_path / "nu" / "exista"
    R.save(target, R.new("2026-09-18"))
    assert (target / "receipt.json").exists()


def test_mark_sets_only_what_it_is_given():
    rec = R.new("x")
    R.mark(rec, "1:5", s1=True)
    assert rec["membri"]["1:5"] == {"s1": True}
    R.mark(rec, "1:5", s2=False)
    assert rec["membri"]["1:5"] == {"s1": True, "s2": False}


def test_incomplete_and_complete():
    rec = R.new("x")
    R.mark(rec, "a", s1=True, s2=True)
    R.mark(rec, "b", s1=True, s2=False)   # stage2 failed
    R.mark(rec, "c", s1=False, s2=False)  # not at all
    assert R.incomplete(rec) == {"b", "c"}
    assert not R.is_complete(rec)

    R.mark(rec, "b", s2=True)
    R.mark(rec, "c", s1=True, s2=True)
    assert R.incomplete(rec) == set()
    assert R.is_complete(rec)
