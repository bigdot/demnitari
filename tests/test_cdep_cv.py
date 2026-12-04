from pathlib import Path

from scrapers.cdep import cv_contacts, cv_text, parse_cv

FIXTURES = Path(__file__).parent / "fixtures"


def cv(name: str) -> dict:
    html = (FIXTURES / f"cv_{name}.html").read_text(encoding="utf-8", errors="replace")
    return parse_cv(html)


def test_cv_europass_email_and_facebook():
    c = cv("adomnicai")
    assert c["email"] == "mirela_adomnicai@yahoo.com"
    assert c["facebook"] == "https://www.facebook.com/mirelaelena.adomnicai"


def test_cv_old_format_email_only():
    c = cv("fifor")
    assert c["email"] == "mfifor@yahoo.com"
    assert "facebook" not in c


def test_cv_text_gives_the_clean_text_for_the_llm():
    # the raw CV text (chrome stripped) for stage 2 — the LLM receives it
    html = (FIXTURES / "cv_fifor.html").read_text(encoding="utf-8", errors="replace")
    t = cv_text(html)
    assert "mfifor@yahoo.com" in t         # the actual content stays
    assert "cameradeputatilor" not in t    # the institution's chrome is gone


def test_cv_text_starts_with_the_cv_not_with_the_site_menu():
    html = (FIXTURES / "cv_fifor.html").read_text(encoding="utf-8", errors="replace")
    t = cv_text(html)
    assert "Deputaţi în ordine alfabetică" not in t  # the navigation column, removed
    assert t.index("Curriculum Vitae") < 100


# --- cv_contacts: what leaves the CV for the LLM (header + the contacts found, in context) ---

_FILLER = "Activitate si responsabilitati diverse in cadrul institutiei. " * 20  # ~1200 chars


def test_cv_contacts_the_header_goes_verbatim():
    text = "Ion POP Curriculum Vitae E-mail ion@yahoo.com Web www.ionpop.ro " + _FILLER
    out = cv_contacts(text)
    assert out.startswith("ANTET: Ion POP Curriculum Vitae E-mail ion@yahoo.com")
    assert "CONTACT" not in out  # what is in the header is not listed a second time


def test_cv_contacts_finds_the_contact_at_the_tail_with_context():
    # the real case (Tanasă): the personal blog was past character 5000, lost to the cut
    text = ("Ion POP Curriculum Vitae " + _FILLER * 8
            + "Editor al blogului www.ionpop.ro , peste 2000 de articole publicate.")
    assert len(text) > 9000
    out = cv_contacts(text)
    line = [l for l in out.splitlines() if l.startswith("CONTACT")]
    assert len(line) == 1
    assert "[url: www.ionpop.ro]" in line[0]
    assert "Editor al blogului" in line[0]  # the context the model decides ownership from
    assert len(out) < 1200                  # not the whole CV


def test_cv_contacts_groups_what_sits_in_the_same_place_and_drops_duplicates():
    text = ("Ion POP Curriculum Vitae " + _FILLER
            + "Liceul X, tel. 0257231726, email: liceu@yahoo.ro , web: https://liceu.ro " + _FILLER
            + "Absolvent al Liceului X ( https://liceu.ro )")
    lines = [l for l in cv_contacts(text).splitlines() if l.startswith("CONTACT")]
    assert len(lines) == 1  # a single place; the second occurrence of liceu.ro is not repeated
    assert "telefon: 0257231726; email: liceu@yahoo.ro; url: https://liceu.ro" in lines[0]


def test_cv_contacts_the_domain_of_an_email_is_not_a_link():
    text = "Ion POP Curriculum Vitae " + _FILLER + "E-mail personal ion@ionpop.ro si atat."
    lines = [l for l in cv_contacts(text).splitlines() if l.startswith("CONTACT")]
    assert lines and "[email: ion@ionpop.ro]" in lines[0]


def test_cv_contacts_empty_cv():
    assert cv_contacts("") == ""


def test_no_institutional_noise():
    # the Chamber's links (facebook/twitter/instagram/youtube in header+footer)
    # are not the deputy's contacts
    for name in ("adomnicai", "fifor"):
        c = cv(name)
        for v in c.values():
            assert "cameradeputatilor" not in v
            assert "cdep_ro" not in v
            assert "Parlamentul-Romaniei" not in v
