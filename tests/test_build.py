import json

import pytest

from scrapers.constituencies import CONSTITUENCIES, code_for_nr
from scrapers.build import assemble_member, validate, write_logos


class _LogoFetcher:
    """Returns a few bytes for any logo URL."""

    def get(self, url, **kw):
        return type("R", (), {"content": b"GIF89a-fake"})()


def test_write_logos_copies_indep_from_assets(tmp_path):
    # no cdep logo -> only the manual logo; it is copied from scrapers/assets/
    class _NoLogo:
        def get(self, url, **kw):
            raise AssertionError("it should not download anything")

    write_logos({}, tmp_path, _NoLogo())
    assert (tmp_path / "sigle" / "indep.svg").exists()
    m = json.loads((tmp_path / "sigle" / "manifest.json").read_text())
    assert m["Indep."] == "sigle/indep.svg"


def test_write_logos_merges_does_not_clobber(tmp_path):
    # the first run (full) adds one party; the second (like --continue, partial)
    # another party -> the manifest keeps both, it is not emptied
    write_logos({"Partidul X": "https://www.cdep.ro/aleg/px2020.jpg"}, tmp_path, _LogoFetcher())
    write_logos({"Partidul Y": "https://www.cdep.ro/aleg/py2020.jpg"}, tmp_path, _LogoFetcher())
    m = json.loads((tmp_path / "sigle" / "manifest.json").read_text())
    assert "Partidul X" in m and "Partidul Y" in m
    assert m["Indep."] == "sigle/indep.svg"  # the manual one is always present


def test_the_constituency_table():
    assert len(CONSTITUENCIES) == 43
    assert code_for_nr(1) == "AB"
    assert code_for_nr(13) == "CJ"
    assert code_for_nr(42) == "B"
    assert code_for_nr(43) == "DIA"
    codes = [c["cod"] for c in CONSTITUENCIES]
    assert len(set(codes)) == 43


_SENATOR_PROFILE = "https://www.cdep.ro/pls/parlam/structura2015.mp?idm=106&cam=1&leg=2024"


def _list_entry(**kw):
    return {
        "idm": 106, "nume_complet": "Fifor Mihai-Viorel", "grup": "PSD",
        "email": None, "linkuri": [],
        "profil_url": "https://www.cdep.ro/pls/parlam/structura2015.mp?idm=106&cam=2&leg=2024",
        **kw,
    }


def _profile(**kw):
    return {
        "nume": "FIFOR", "prenume": "Mihai-Viorel",
        "partid": "Partidul Social Democrat", "partide_precedente": {},
        "grup_parlamentar": "Grupul parlamentar al PSD",
        "grupuri_parlamentare_precedente": {}, "afiliat": True,
        "foto": "https://www.cdep.ro/parlamentari/l2024/F.JPG",
        "circumscriptie_nr": 2, "cv_url": "https://www.cdep.ro/...pag=0",
        "birouri": ["Arad, Bld. Revolutiei, Nr. 74"],
        **kw,
    }


def test_assemble_full_deputy():
    p = assemble_member(
        _list_entry(email="mihai.fifor@cdep.ro", linkuri=["https://www.facebook.com/fifor"]),
        _profile(),
        cv={"email": "mfifor@yahoo.com"},
        bio=None,
    )
    assert p["nume"] == "FIFOR"
    assert p["grup"] == "PSD"  # the short name, from the list
    assert p["grup_long"] == "Grupul parlamentar al PSD"
    c = p["contacts"]
    assert c["official_email"] == "mihai.fifor@cdep.ro"
    assert c["offices"] == ["Arad, Bld. Revolutiei, Nr. 74"]
    assert c["other_emails"] == ["mfifor@yahoo.com"]
    assert {"facebook": "https://www.facebook.com/fifor"} in c["socials"]
    assert c["numbers"] == []


def test_contact_email_that_is_not_a_parliament_one_is_not_official():
    # the real case: senat.ro lists the group's gmail as the contact email
    p = assemble_member(
        _list_entry(email=None), _profile(), cv=None,
        bio={"email": "psdsenat2016@gmail.com", "telefon": None, "birouri": []},
    )
    assert p["contacts"]["official_email"] is None
    assert p["contacts"]["other_emails"] == ["psdsenat2016@gmail.com"]


def test_senator_does_not_get_a_cdep_address():
    # senator: the only official email admitted is @senat.ro
    p = assemble_member(
        _list_entry(profil_url=_SENATOR_PROFILE, email="ion.pop@cdep.ro"), _profile(), cv=None,
        bio={"email": "ion.pop@senat.ro", "telefon": None, "birouri": []},
    )
    assert p["contacts"]["official_email"] == "ion.pop@senat.ro"
    assert p["contacts"]["other_emails"] == []


def test_mandate_party_from_the_first_previous_party():
    # party-switcher: mandate = the first formation (chronologically), not the
    # current one; shortened
    p = assemble_member(
        _list_entry(),
        _profile(partid="Partidul Umanist Social Liberal",
                 partide_precedente={"2024-12_2025-09": "Partidul Social Democrat"}),
        None, None,
    )
    assert p["partid_mandat"] == "PSD"
    assert p["partid"] == "PUSL"
    assert p["partid_long"] == "Partidul Umanist Social Liberal"


def test_mandate_party_is_the_current_one_if_they_never_switched():
    p = assemble_member(
        _list_entry(),
        _profile(partid="Partidul Social Democrat", partide_precedente={}),
        None, None,
    )
    assert p["partid_mandat"] == "PSD"


def test_no_party_becomes_independent():
    # left the party (fara adeziune) and is not a minority MP -> independent
    p = assemble_member(
        _list_entry(),
        _profile(partid="Fără adeziune la formaţiunea politică POT pentru care a candidat",
                 partide_precedente={"2024-12_2025-03": "Partidul Oamenilor Tineri"}),
        None, None,
    )
    assert p["partid"] == "Indep."
    assert p["partid_long"] == "Indep."
    assert p["partid_mandat"] == "POT"  # who they were elected with


def test_minority_mp_does_not_become_independent():
    # minority MP without a party, BUT with an organization -> not "independent"
    p = assemble_member(
        _list_entry(),
        _profile(partid=None, partide_precedente={},
                 organizatie="Forumul German", grup_parlamentar="Deputaţi neafiliaţi"),
        None, None,
    )
    assert p["partid"] is None
    assert p["organizatie"] == "Forumul German"


def test_hash_is_a_checksum_over_text_and_record():
    base = assemble_member(_list_entry(), _profile(text_profil="TEXT"), None, None)

    # same text + same record -> same hash
    same = assemble_member(_list_entry(), _profile(text_profil="TEXT"), None, None)
    assert base["profile_text_hash"] == same["profile_text_hash"]

    # profile text changed -> hash changed
    other_text = assemble_member(_list_entry(), _profile(text_profil="ALT"), None, None)
    assert other_text["profile_text_hash"] != base["profile_text_hash"]

    # mechanical field changed (group), same text -> hash changed
    other_group = assemble_member(_list_entry(grup="AUR"), _profile(text_profil="TEXT"), None, None)
    assert other_group["profile_text_hash"] != base["profile_text_hash"]


def test_hash_includes_the_cv_text():
    # the CV reaches the LLM; a change in the CV alone must re-trigger stage 2
    without = assemble_member(_list_entry(), _profile(text_profil="T"), None, None)
    with_cv = assemble_member(_list_entry(), _profile(text_profil="T"), None, None,
                              cv_text="CV NOU CU TELEFON")
    assert with_cv["profile_text_hash"] != without["profile_text_hash"]


def test_assemble_senator_with_biography():
    p = assemble_member(
        _list_entry(profil_url=_SENATOR_PROFILE),
        _profile(birouri=[]),
        cv=None,
        bio={"email": "a@senat.ro", "telefon": "0791650126",
             "birouri": ["Str. X nr. 1, Targoviste"]},
    )
    c = p["contacts"]
    assert c["official_email"] == "a@senat.ro"
    assert c["offices"] == ["Str. X nr. 1, Targoviste"]
    assert c["numbers"] == ["0791650126"]


def _const(nr, n_dep, n_sen):
    return {
        "nr": nr, "cod": code_for_nr(nr),
        "deputati": [{"nume": f"D{i}"} for i in range(n_dep)],
        "senatori": [{"nume": f"S{i}"} for i in range(n_sen)],
    }


def test_validation_passes_on_plausible_data():
    data = [_const(nr, 8, 3) for nr in range(1, 44)]
    validate(data)  # does not raise


def test_validation_fails_on_too_few_deputies():
    data = [_const(nr, 2, 3) for nr in range(1, 44)]
    with pytest.raises(ValueError, match="deputies"):
        validate(data)


def test_validation_fails_on_a_missing_constituency():
    data = [_const(nr, 8, 3) for nr in range(1, 43)]  # without Diaspora
    with pytest.raises(ValueError, match="43"):
        validate(data)


def test_validation_fails_on_an_empty_constituency():
    data = [_const(nr, 8, 3) for nr in range(1, 44)]
    data[12]["senatori"] = []
    with pytest.raises(ValueError, match="empty"):
        validate(data)
