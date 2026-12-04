from pathlib import Path

from scrapers.localities import build_localities

FIXTURE = Path(__file__).parent / "fixtures" / "siruta_sample.csv"


def _all():
    return build_localities(FIXTURE.read_text(encoding="utf-8-sig"))


def test_only_real_localities_plus_diaspora():
    # fixture: 42 counties (NIV 1, excluded), 3 administrative units (NIV 2,
    # excluded), 6 localities (NIV 3) + the synthetic Diaspora entry
    loc = _all()
    assert len(loc) == 7


def test_titlecase_and_modern_diacritics():
    loc = _all()
    turda_cj = next(l for l in loc if l["siruta"] == 55268)
    assert turda_cj["nume"] == "Turda"
    assert turda_cj["judet"] == "CJ"
    assert turda_cj["cauta"] == "turda"
    assert turda_cj["rang"] == 9  # municipality (TIP 9)
    cluj = next(l for l in loc if l["siruta"] == 54984)
    assert cluj["nume"] == "Cluj-Napoca"
    sector = next(l for l in loc if l["siruta"] == 179141)
    # the SIRUTA cedillas (Ş) become modern comma-below letters (ș)
    assert sector["nume"] == "București Sectorul 1"
    assert sector["judet"] == "B"
    assert sector["cauta"] == "bucuresti sectorul 1"


def test_connectives_stay_lowercase():
    loc = _all()
    vlm = next(l for l in loc if l["siruta"] == 32036)
    assert vlm["nume"] == "Valea lui Mihai"
    assert vlm["judet"] == "BH"


def test_name_collisions_stay_separate():
    loc = _all()
    turda = [l for l in loc if l["cauta"] == "turda"]
    assert {l["judet"] for l in turda} == {"CJ", "TL"}


def test_diaspora_present():
    loc = _all()
    dia = next(l for l in loc if l["judet"] == "DIA")
    assert dia["siruta"] == 0
    assert "diaspora" in dia["cauta"]
