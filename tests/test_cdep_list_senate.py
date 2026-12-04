from pathlib import Path

import pytest

from scrapers.cdep import parse_list

FIXTURE = Path(__file__).parent / "fixtures" / "cdep_par_c_senat.html"


@pytest.fixture(scope="module")
def lst():
    return parse_list(FIXTURE.read_text(encoding="utf-8", errors="replace"))


def test_all_constituencies_present(lst):
    assert len(lst) == 43
    assert lst[13]["nr"] == 14
    assert lst[13]["nume"] == "CONSTANŢA"


def test_total_number_of_senators(lst):
    everyone = [s for c in lst for s in c["deputati"]]
    assert len(everyone) == 134
    assert len({s["idm"] for s in everyone}) == 134


def test_senator_constanta(lst):
    constanta = lst[13]["deputati"]
    stroe = next(s for s in constanta if s["idm"] == 109)
    assert stroe["nume_complet"] == "Stroe Felix"
    assert stroe["grup"] == "PSD"
    assert stroe["email"] is None
    assert "cam=1" in stroe["profil_url"]


def test_no_email_published_in_the_senate_list(lst):
    everyone = [s for c in lst for s in c["deputati"]]
    assert all(s["email"] is None for s in everyone)
