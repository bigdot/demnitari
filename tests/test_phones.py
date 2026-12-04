import pytest

from scrapers import phones


@pytest.mark.parametrize("raw,expected", [
    ("0726.200.645", "+40726200645"),      # national with dots
    ("0726200645", "+40726200645"),        # national, no separators
    ("0726 200 645", "+40726200645"),      # national with spaces
    ("+40 723 257 640", "+40723257640"),   # international with spaces
    ("+ 40 723 257 640", "+40723257640"),  # plus split off by a space
    ("(+40) 234588884", "+40234588884"),   # prefix in parentheses
    ("0040726200645", "+40726200645"),     # 00 instead of +
    ("0364 808 736", "+40364808736"),      # landline Cluj
    ("021 414 27 09", "+40214142709"),     # landline Bucharest
])
def test_normalize_to_e164(raw, expected):
    assert phones.normalize([raw]) == [expected]


def test_normalize_dedupes_the_same_number_in_different_formats():
    assert phones.normalize(["0726.200.645", "0726 200 645", "+40 723 257 640"]) == [
        "+40726200645", "+40723257640"]


@pytest.mark.parametrize("junk", [
    "0006735532",          # slice of Cosa's Facebook ID
    "0508997436",          # same, Abrudean
    "065275904",           # too short
    "sunati la cabinet",   # text from the LLM
    "",
])
def test_normalize_drops_what_is_not_a_valid_number(junk):
    assert phones.normalize([junk]) == []


def test_find_the_number_in_free_text():
    assert phones.find("Telefon:\xa00712212558") == ["0712212558"]
    assert phones.find("🗓️Programare: 📞0364 808 736 sau 🌐 oanamurariu.ro") == ["0364 808 736"]


@pytest.mark.parametrize("text", [
    "https://www.facebook.com/profile.php?id=100067355326622",   # the real Cosa case
    "www.facebook.com/Abrudean-Mircea-105089974364982",          # the real Abrudean case
    "n. 11 sep. 1988, HCD nr.109/2024, idm=213",
])
def test_find_does_not_take_slices_of_other_digit_strings(text):
    assert phones.find(text) == []
