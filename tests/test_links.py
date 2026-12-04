from scrapers import links


def test_valid_url_gets_a_protocol():
    assert links.normalize_url("oanamurariu.ro/audiente") == "https://oanamurariu.ro/audiente"
    assert links.normalize_url(" http://sighiartau.ro/ ") == "http://sighiartau.ro/"


def test_what_is_not_a_url_is_rejected():
    # the real case (Coleşa): host without a TLD, invented by the model
    assert links.normalize_url("https://camera-deputaţilor/alin-colesa") is None
    for bad in ("Călin Gal", "Mihai-Cosmin Pascariu", "", None, 5, "ftp://x.ro", "mailto:a@b.ro"):
        assert links.normalize_url(bad) is None


def test_classify_by_host_not_by_substring():
    assert links.classify("https://www.youtube.com/@allencoliban") == "youtube"
    assert links.classify("https://m.facebook.com/x") == "facebook"
    assert links.classify("https://twitter.com/x") == "x"
    assert links.classify("https://www.linux.com/") == "site"  # "x.com" is only in the tail
    assert links.classify("https://ionpop.ro/despre-facebook") == "site"


def test_website_that_is_a_social_network_moves_to_socials():
    # the real case (Coliban): the YouTube channel entered as the website
    c = {"website": "https://www.youtube.com/@allencoliban", "socials": []}
    links.normalize(c)
    assert c == {"website": None,
                 "socials": [{"youtube": "https://www.youtube.com/@allencoliban"}]}


def test_invalid_socials_dropped_network_corrected_and_deduped():
    c = {"website": "ionpop.ro", "socials": [
        {"facebook": "Ion Pop"},                           # a name, not a URL
        {"facebook": "www.instagram.com/ionpop"},          # wrong label
        {"instagram": "https://instagram.com/ionpop/"},    # duplicate
        {"telegram": "https://t.me/ionpop"},               # unknown network: it stays
    ]}
    links.normalize(c)
    assert c == {"website": "https://ionpop.ro", "socials": [
        {"instagram": "https://www.instagram.com/ionpop"},
        {"telegram": "https://t.me/ionpop"},
    ]}
