from pathlib import Path

import pytest

from scrapers.cdep import parse_profile

FIXTURES = Path(__file__).parent / "fixtures"


def profile(name: str) -> dict:
    html = (FIXTURES / f"profil_{name}.html").read_text(encoding="utf-8", errors="replace")
    return parse_profile(html)


def test_surname_and_given_name_from_capitals():
    p = profile("fifor")
    assert p["nume"] == "FIFOR"
    assert p["prenume"] == "Mihai-Viorel"


def test_surname_with_capital_diacritics():
    p = profile("adomnicai")
    assert p["nume"] == "ADOMNICĂI"
    assert p["prenume"] == "Mirela Elena"


def test_party_and_group_without_history():
    p = profile("fifor")
    assert p["partid"] == "Partidul Social Democrat"
    assert p["partide_precedente"] == {}
    assert p["grup_parlamentar"] == "Grupul parlamentar al Partidului Social Democrat"
    assert p["grupuri_parlamentare_precedente"] == {}
    assert p["afiliat"] is True


def test_party_switcher_with_history():
    p = profile("nagy")
    assert p["partid"].startswith("Fără adeziune")
    assert p["partide_precedente"] == {"2024-12_2026-06": "Partidul S.O.S. România"}
    assert p["grup_parlamentar"] == "Deputaţi neafiliaţi"
    assert p["grupuri_parlamentare_precedente"] == {
        "2024-12_2026-06": "Grupul parlamentar SOS România"
    }
    assert p["afiliat"] is False


def test_photo_and_constituency():
    p = profile("fifor")
    assert p["foto"] == "https://www.cdep.ro/parlamentari/l2024/FiforMihaiViorel.JPG"
    assert p["circumscriptie_nr"] == 2


def test_cv_url_present_and_absent():
    assert profile("fifor")["cv_url"] is not None
    assert "pag=0" in profile("fifor")["cv_url"]
    assert profile("gavrila")["cv_url"] is None


def test_offices():
    assert profile("fifor")["birouri"] == ["Arad, Bld. Revolutiei, Nr. 74, Jud. Arad"]
    assert len(profile("adomnicai")["birouri"]) == 2
    # the "email: ..." row slipped into the office section is not an address
    assert profile("gavrila")["birouri"] == [
        "Str. Regina Maria nr.10, birou 2, Alba Iulia, jud.ALBA"
    ]


def test_senator_profile_same_parser():
    p = profile("stroe")
    assert p["nume"] == "STROE"
    assert p["prenume"] == "Felix"
    assert p["circumscriptie_nr"] == 14
    assert p["birouri"] == []
    assert p["cv_url"] is None


def test_invalid_profile_gives_a_clear_error():
    import pytest

    from scrapers.cdep import parse_profile

    with pytest.raises(ValueError, match="mp-profile-name2025"):
        parse_profile("<html><body>ORDS a avut o zi proasta</body></html>")


def test_offices_stay_raw_lines_for_the_llm():
    # the mechanical parser no longer untangles emoji/phone/site — it leaves the
    # raw lines for stage 2 (LLM). Oana Murariu writes her offices with emoji;
    # they stay here.
    p = profile("murariu")
    assert any("Cluj-Napoca" in b for b in p["birouri"])
    # the full profile text is available as input for the LLM
    assert "text_profil" in p and len(p["text_profil"]) > 100
    assert "contacte_birou" not in p
