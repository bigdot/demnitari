import json

from scrapers.llm import LLMClient, hash_text

# NB: phones are not validated/normalized here — the LLM only proposes them;
# E.164 + validation happen in one place, at the end (tests/test_phones.py)


def test_hash_stable_and_sensitive():
    assert hash_text("a", "b") == hash_text("a", "b")
    assert hash_text("a", "b") != hash_text("a", "c")
    # the separator prevents collisions between different concatenations
    assert hash_text("ab", "c") != hash_text("a", "bc")


def _client_with_response(obj) -> LLMClient:
    c = LLMClient(api_key="test")
    c._post = lambda payload: {"choices": [{"message": {"content": json.dumps(obj)}}]}
    return c


def test_batch_cleans_and_validates_per_id():
    c = _client_with_response(
        {
            "213": {
                "contacts": {
                    "official_email": None,
                    "other_emails": ["oana@murariu.legal"],
                    "offices": ["  Cluj-Napoca, Str. X nr. 1  ", "", "Huedin, Str. Y"],
                    "numbers": ["0364 808 736", "text invalid"],
                    "socials": [{"facebook": "fb.com/oana"}, {"bad": 5}],
                    "website": "oanamurariu.ro",
                }
            }
        }
    )
    r = c.refine_batch([{"id": 213, "text": "t", "record": {}}])["213"]["contacts"]
    assert r["offices"] == ["Cluj-Napoca, Str. X nr. 1", "Huedin, Str. Y"]  # empty one dropped
    assert r["numbers"] == ["0364 808 736", "text invalid"]  # validation is at the end
    assert r["other_emails"] == ["oana@murariu.legal"]
    assert r["socials"] == [{"facebook": "https://fb.com/oana"}]  # {bad:5} rejected
    assert r["website"] == "https://oanamurariu.ro"  # protocol added


def test_corrects_name_group_affiliation_party():
    c = _client_with_response({
        "2:115": {
            "nume": "GAVRILESCU", "prenume": "Graţiela Leocadia",
            "grup": "PSD", "afiliere": "afiliat", "partid": "PUSL",
        }
    })
    r = c.refine_batch([{"id": "2:115", "text": "t",
                         "record": {"nume": "GAVRILESCU"}}])["2:115"]
    assert r["grup"] == "PSD"
    assert r["afiliere"] == "afiliat"
    assert r["partid"] == "PUSL"


def test_null_party_is_not_stored():
    # partid=null from the LLM is not stored — the mechanical parser handles the null
    c = _client_with_response({"2:114": {"partid": None}})
    r = c.refine_batch([{"id": "2:114", "text": "t", "record": {}}])["2:114"]
    assert "partid" not in r


def test_llm_shortens_the_mandate_party():
    # the mechanical baseline comes in the long form; the LLM shortens it to the abbreviation
    c = _client_with_response({"2:114": {"partid_mandat": "POT"}})
    r = c.refine_batch([{"id": "2:114", "text": "t",
        "record": {"partid_mandat": "Partidul Oamenilor Tineri"}}])["2:114"]
    assert r["partid_mandat"] == "POT"


def test_party_cannot_be_the_group_name():
    # guardrail: the LLM cannot put the group as the party (Teslariu: group PNL)
    c = _client_with_response({"2:300": {"partid": "PNL"}})
    r = c.refine_batch([{"id": "2:300", "text": "t",
                         "record": {"grup": "PNL"}}])["2:300"]
    assert "partid" not in r


def test_hallucinated_surname_is_rejected():
    # the LLM cannot change the surname from the mechanical record
    c = _client_with_response({"2:40": {"nume": "POPESCU", "prenume": "Simona"}})
    r = c.refine_batch([{"id": "2:40", "text": "t",
                         "record": {"nume": "BUCURA-OPRESCU"}}])["2:40"]
    assert "nume" not in r  # rejected: the surname does not match


def test_unknown_group_is_rejected():
    c = _client_with_response({"5": {"grup": "Partidul Inventat"}})
    r = c.refine_batch([{"id": 5, "text": "t", "record": {}}])["5"]
    assert "grup" not in r


def test_non_string_numbers_are_rejected():
    c = _client_with_response({"5": {"contacts": {"numbers": ["0726 200 645", 5, None, "  "]}}})
    r = c.refine_batch([{"id": 5, "text": "t"}])["5"]["contacts"]
    assert r["numbers"] == ["0726 200 645"]


def test_email_without_an_at_sign_rejected():
    c = _client_with_response({"5": {"contacts": {"other_emails": ["contact punct ro"]}}})
    r = c.refine_batch([{"id": 5, "text": "t"}])["5"]["contacts"]
    assert r["other_emails"] == []


def test_emails_proposed_by_the_model_are_validated_against_the_members_chamber():
    # the id is the uid: "1:…" = senator -> the only official admitted is @senat.ro
    c = _client_with_response({"1:5": {"contacts": {
        "official_email": "psdsenat2016@gmail.com",
        "other_emails": ["ion.pop@senat.ro", "ion.pop@cdep.ro",
                         "https://www.tiktok.com/@ionpop"]}}})
    r = c.refine_batch([{"id": "1:5", "text": "E-mail: Ion.Pop@senat.ro"}])["1:5"]["contacts"]
    assert r["official_email"] == "ion.pop@senat.ro"
    # the gmail is not official; @cdep.ro on a senator and the URL are not admitted at all
    assert r["other_emails"] == ["psdsenat2016@gmail.com"]


def test_official_built_by_the_model_from_the_name_is_not_admitted():
    # the real case (CI, 21.09): 65 prenume.nume@senat.ro / @cdep.ro addresses that
    # appeared nowhere in the member's data
    c = _client_with_response({
        "1:13": {"contacts": {"official_email": "ilie-gavril.bolojan@senat.ro"}},
        "2:86": {"contacts": {"official_email": None,
                              "other_emails": ["andrei.csillag@cdep.ro", "csillag@yahoo.com"]}},
        "2:10": {"contacts": {"official_email": "lucian.andrusca@cdep.ro"}},
    })
    r = c.refine_batch([
        {"id": "1:13", "text": "BOLOJAN Ilie-Gavril, senator", "record": {"nume": "BOLOJAN"}},
        {"id": "2:86", "text": "CSILLAG Andrei", "cv": "ANTET: E-mail csillag@yahoo.com"},
        # written in the CV data (different capitalization) -> admitted
        {"id": "2:10", "text": "ANDRUŞCĂ", "cv": "CONTACT [email: Lucian.andrusca@cdep.ro] CONTEXT: …"},
    ])
    assert r["1:13"]["contacts"]["official_email"] is None
    assert r["2:86"]["contacts"]["official_email"] is None  # not even slipped in through other_emails
    assert r["2:86"]["contacts"]["other_emails"] == ["csillag@yahoo.com"]
    assert r["2:10"]["contacts"]["official_email"] == "lucian.andrusca@cdep.ro"


def test_transient_error_propagates_after_a_single_attempt():
    # the client does not sleep and does not retry: a 503 comes out right away,
    # and the retry with backoff is done by the build's worker (it does not hold
    # up the other batches)
    import pytest

    c = LLMClient(api_key="test")
    calls = []

    def fail(payload):
        calls.append(1)
        raise RuntimeError("503 Service Unavailable")

    c._post = fail
    with pytest.raises(RuntimeError, match="503"):
        c.refine_batch([{"id": 5, "text": "t"}])
    assert len(calls) == 1


def test_all_models_on_429_raises():
    import pytest

    c = LLMClient(models=["model-a", "model-b"], api_key="test")

    def quota(payload):
        raise RuntimeError("429 Too Many Requests")

    c._post = quota
    with pytest.raises(RuntimeError, match="429"):
        c.refine_batch([{"id": 5, "text": "t"}])


def test_rotates_the_model_on_429():
    c = LLMClient(models=["model-a", "model-b"], api_key="test")
    used = []

    def post(payload):
        used.append(payload["model"])
        if payload["model"] == "model-a":
            raise RuntimeError("429 Too Many Requests")
        return {"choices": [{"message": {"content": '{"5": {"contacts": {"numbers": ["0364 808 736"]}}}'}}]}

    c._post = post
    r = c.refine_batch([{"id": 5, "text": "t", "record": {}}])
    assert r["5"]["contacts"]["numbers"] == ["0364 808 736"]
    assert "model-a" in used and "model-b" in used
    # after a is exhausted, it stays on b for the following batches
    assert c.model == "model-b"


def test_prompt_includes_all_members_of_the_batch():
    c = LLMClient(api_key="test")
    captured = {}
    c._post = lambda payload: captured.update(payload) or {
        "choices": [{"message": {"content": "{}"}}]
    }
    c.refine_batch([
        {"id": 213, "text": "TEXT_UNU", "birouri": ["MEC_UNU"]},
        {"id": 999, "text": "TEXT_DOI", "birouri": []},
    ])
    sent = captured["messages"][0]["content"]
    assert "TEXT_UNU" in sent and "TEXT_DOI" in sent
    assert "213" in sent and "999" in sent


def test_prompt_includes_the_cv_and_the_instruction():
    c = LLMClient(api_key="test")
    captured = {}
    c._post = lambda payload: captured.update(payload) or {
        "choices": [{"message": {"content": "{}"}}]
    }
    c.refine_batch([
        {"id": 213, "text": "PROFIL", "cv": "TEXT_CV_UNIC", "record": {}},
    ])
    sent = captured["messages"][0]["content"]
    assert "date CV:" in sent
    assert "TEXT_CV_UNIC" in sent
    # the prompt explains the format of the CV extract and that the model decides from context
    assert "ANTET:" in sent and "CONTACT [" in sent and "CONTEXT:" in sent
    assert "institut" in sent.lower()
