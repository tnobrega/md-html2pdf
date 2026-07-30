from app.config import Settings


def test_api_keys_csv_vira_lista():
    s = Settings(api_keys="chave1, chave2 ,chave3")
    assert s.api_key_list == ["chave1", "chave2", "chave3"]


def test_api_keys_unica():
    s = Settings(api_keys="so-uma")
    assert s.api_key_list == ["so-uma"]


def test_defaults():
    s = Settings(api_keys="k")
    assert s.cache_ttl_seconds == 3600
    assert s.allow_external_assets is False
    assert s.max_html_bytes == 10 * 1024 * 1024
    assert s.job_timeout_seconds == 120
    assert s.result_ttl_seconds == 3600
