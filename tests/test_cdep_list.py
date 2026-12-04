from pathlib import Path

import pytest

from scrapers.cdep import parse_list

FIXTURE = Path(__file__).parent / "fixtures" / "cdep_par_c.html"


@pytest.fixture(scope="module")
def lst():
    return parse_list(FIXTURE.read_text(encoding="utf-8", errors="replace"))


def test_all_constituencies_present(lst):
    assert len(lst) == 43
    assert lst[0]["nr"] == 1
    assert lst[0]["nume"] == "ALBA"
    assert lst[42]["nr"] == 43
    assert lst[42]["nume"] == "DIASPORA"


def test_total_number_of_deputies(lst):
    everyone = [d for c in lst for d in c["deputati"]]
    assert len(everyone) == 330
    # idm unique per deputy
    assert len({d["idm"] for d in everyone}) == 330


def test_deputy_with_email(lst):
    alba = lst[0]["deputati"]
    gavrila = next(d for d in alba if d["idm"] == 114)
    assert gavrila["nume_complet"] == "Gavrilă Bianca-Eugenia"
    assert gavrila["grup"] == "UPR"
    assert gavrila["email"] == "bianca.gavrila@cdep.ro"
    assert (
        gavrila["profil_url"]
        == "https://www.cdep.ro/ords/pls/parlam/structura2015.mp?idm=114&cam=2&leg=2024"
    )


def test_deputy_without_email(lst):
    alba = lst[0]["deputati"]
    bara = next(d for d in alba if d["nume_complet"] == "Bara Nicolae-Adrian")
    assert bara["grup"] == "PSD"
    assert bara["afiliat_grup"] is False
    assert bara["email"] is None


def test_member_affiliated_to_a_group_is_split(lst):
    # the "PSD<br>afiliat" cell is not glued into "PSDafiliat"
    everyone = [d for c in lst for d in c["deputati"]]
    gavrilescu = next(d for d in everyone if d["nume_complet"].startswith("Gavrilescu"))
    assert gavrilescu["grup"] == "PSD"
    assert gavrilescu["afiliat_grup"] is True
