from pathlib import Path

import pytest

from scrapers.cdep import parse_list
from scrapers.mapping import map_senators
from scrapers.senat import parse_senator_list

FIXTURES = Path(__file__).parent / "fixtures"


def test_senator_list_from_senat_ro():
    html = (FIXTURES / "senat_lista.html").read_text(encoding="utf-8", errors="replace")
    senators = parse_senator_list(html)
    assert len(senators) == 134  # dedup: the cards appear several times in the page
    dobra = next(s for s in senators if s["guid"] == "5cb3f164-6f0c-449b-bc2e-457c5e9bf73c")
    assert dobra["nume"] == "DOBRA Elena-Adelina"


def test_mapping_is_complete_1_to_1():
    cdep = parse_list(
        (FIXTURES / "cdep_par_c_senat.html").read_text(encoding="utf-8", errors="replace")
    )
    senat = parse_senator_list(
        (FIXTURES / "senat_lista.html").read_text(encoding="utf-8", errors="replace")
    )
    mapping = map_senators(cdep, senat)
    assert len(mapping) == 134
    assert len(set(mapping.values())) == 134


def test_bolojan_caught_by_fallback():
    # cdep: "Bolojan Ilie-Gavril" / senat.ro: "BOLOJAN Ilie" — match on a token subset
    cdep = parse_list(
        (FIXTURES / "cdep_par_c_senat.html").read_text(encoding="utf-8", errors="replace")
    )
    senat = parse_senator_list(
        (FIXTURES / "senat_lista.html").read_text(encoding="utf-8", errors="replace")
    )
    mapping = map_senators(cdep, senat)
    bolojan_idm = next(
        s["idm"] for c in cdep for s in c["deputati"] if s["nume_complet"].startswith("Bolojan")
    )
    guid = mapping[bolojan_idm]
    bolojan_senat = next(s for s in senat if s["guid"] == guid)
    assert bolojan_senat["nume"] == "BOLOJAN Ilie"


def test_missing_senator_raises():
    cdep = parse_list(
        (FIXTURES / "cdep_par_c_senat.html").read_text(encoding="utf-8", errors="replace")
    )
    senat = parse_senator_list(
        (FIXTURES / "senat_lista.html").read_text(encoding="utf-8", errors="replace")
    )
    del senat[0]
    with pytest.raises(ValueError, match="unmapped"):
        map_senators(cdep, senat)
