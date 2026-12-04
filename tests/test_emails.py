from scrapers import emails

DEPUTY, SENATOR = "2:15", "1:15"


def test_find_the_addresses_in_text():
    text = "E-mail: ion.pop@cdep.ro, personal ion_pop+cabinet@yahoo.com. Tel 0721 000 000"
    assert emails.find(text) == ["ion.pop@cdep.ro", "ion_pop+cabinet@yahoo.com"]


def test_url_with_an_at_sign_is_not_an_email():
    # the real case: cdep put a tiktok link under mailto:
    url = "https://www.tiktok.com/@dr.andreibaciu"
    assert not emails.is_valid(url)
    assert emails.find(f"vezi {url} pentru detalii") == []


def test_address_glued_to_a_word_with_diacritics_is_not_cut():
    # the real case (Neacşu's CV): we don't pull "ti.vpm.mn@gov.ro" out of the middle of the word
    assert emails.find("Bucureşti.vpm.mn@gov.ro") == []


def test_invalid_forms():
    for bad in ("contact punct ro", "ion@", "@cdep.ro", "ion@localhost", "ion pop@cdep.ro", None, 5):
        assert not emails.is_valid(bad)
        assert emails.validate(bad, DEPUTY) is None
    assert emails.is_valid("  ion.pop@cdep.ro ")


def test_official_is_only_the_domain_of_their_own_chamber():
    assert emails.validate("ion.pop@cdep.ro", DEPUTY) == "official"
    assert emails.validate("Ion.Pop@SENAT.ro", SENATOR) == "official"
    assert emails.validate("psdsenat2016@gmail.com", SENATOR) == "other"
    assert emails.validate("ion@mail.cdep.ro.example.com", DEPUTY) == "other"


def test_address_from_the_other_chamber_is_not_admitted():
    # the real case (senator Presură): @cdep.ro from her CV as a former deputy —
    # the mailbox closed with the mandate; it is neither official nor "another email"
    assert emails.validate("alexandra.presura@cdep.ro", SENATOR) is None
    assert emails.validate("ion.pop@senat.ro", DEPUTY) is None
    assert emails.admit(["alexandra.presura@cdep.ro"], SENATOR) == (None, [])


def test_admit_takes_the_non_parliament_contact_email_as_a_plain_email():
    # the real case: senat.ro lists the group's gmail as the contact email
    assert emails.admit(["psdsenat2016@gmail.com"], SENATOR) == (None, ["psdsenat2016@gmail.com"])


def test_admit_takes_the_official_wherever_it_is_proposed_and_without_duplicates():
    assert emails.admit([None, "ion@yahoo.com", "ion.pop@cdep.ro", "ION@yahoo.com"], DEPUTY) == (
        "ion.pop@cdep.ro", ["ion@yahoo.com"])


def test_admit_does_not_let_through_what_is_not_an_email():
    assert emails.admit(["https://www.tiktok.com/@dr.andreibaciu", "andrei.baciu@cdep.ro",
                         "fara arond"], DEPUTY) == ("andrei.baciu@cdep.ro", [])
