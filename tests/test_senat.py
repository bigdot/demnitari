from pathlib import Path

from scrapers.senat import extract_postback_fields, parse_biography

FIXTURES = Path(__file__).parent / "fixtures"


def test_postback_fields_from_the_senator_page():
    html = (FIXTURES / "senat_fisa_dobra.html").read_text(encoding="utf-8", errors="replace")
    fields = extract_postback_fields(html)
    assert fields["__VIEWSTATE"]
    assert fields["__VIEWSTATEGENERATOR"]
    # senat.ro has EventValidation disabled — the field is not in the page
    assert "__EVENTVALIDATION" not in fields
    assert fields["__EVENTTARGET"] == "ctl00$B_Center$Repeater14$ctl00$lnkBiog"


def test_biography_contains_the_contacts():
    html = (FIXTURES / "senat_biografie_dobra.html").read_text(
        encoding="utf-8", errors="replace"
    )
    bio = parse_biography(html)
    assert bio["email"] == "adelina.dobra@senat.ro"
    assert bio["telefon"] == "0791650126"
    assert bio["birouri"] == [
        "Str. Poet Grigore Alexandrescu bl. E1, Targoviste, jud. Dambovita",
        "Bdul Panduri nr. 15, bl. D4, sc. B, ap. 2, Mun. Moreni, jud. Dambovita",
    ]
