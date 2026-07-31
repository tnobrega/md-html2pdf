import fakeredis

from app.cache import cache_key, get_pdf, store_pdf


def make_redis():
    return fakeredis.FakeRedis()


def test_miss_retorna_none():
    r = make_redis()
    assert get_pdf(r, "<h1>a</h1>", allow_external=False) is None


def test_store_e_get():
    r = make_redis()
    store_pdf(r, "<h1>a</h1>", False, b"%PDF-fake", ttl=60)
    assert get_pdf(r, "<h1>a</h1>", allow_external=False) == b"%PDF-fake"


def test_allow_external_gera_chave_diferente():
    r = make_redis()
    store_pdf(r, "<h1>a</h1>", False, b"pdf-sem-externos", ttl=60)
    assert get_pdf(r, "<h1>a</h1>", allow_external=True) is None
    assert cache_key("<h1>a</h1>", False) != cache_key("<h1>a</h1>", True)


def test_ttl_aplicado():
    r = make_redis()
    store_pdf(r, "<h1>a</h1>", False, b"pdf", ttl=120)
    assert 0 < r.ttl(cache_key("<h1>a</h1>", False)) <= 120


def test_margin_gera_chave_diferente():
    r = make_redis()
    store_pdf(r, "<h1>a</h1>", False, b"pdf-sem-margem", ttl=60)
    assert get_pdf(r, "<h1>a</h1>", False, margin="12mm") is None
    assert cache_key("<h1>a</h1>", False, "12mm") != cache_key("<h1>a</h1>", False, None)


def test_single_page_gera_chave_diferente():
    r = make_redis()
    store_pdf(r, "<h1>a</h1>", False, b"pdf-paginado", ttl=60)
    assert get_pdf(r, "<h1>a</h1>", False, single_page=True) is None
    assert cache_key("<h1>a</h1>", False, None, True) != cache_key(
        "<h1>a</h1>", False, None, False
    )
