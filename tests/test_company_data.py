import json

from stock_research import company_data
from stock_research.company_data import cached_download


def test_cached_download_reuses_response(tmp_path, monkeypatch):
    calls = []

    def fake_download(url):
        calls.append(url)
        return json.dumps({"status": 200, "data": [url]}).encode()

    monkeypatch.setattr(company_data, "download", fake_download)
    first = cached_download("https://example.test/a", tmp_path)
    second = cached_download("https://example.test/a", tmp_path)
    assert first == second
    assert len(calls) == 1
    assert cached_download("https://example.test/b", tmp_path) != first
    assert len(calls) == 2


def test_cached_download_without_cache_always_fetches(monkeypatch):
    calls = []

    def fake_download(url):
        calls.append(url)
        return b"payload"

    monkeypatch.setattr(company_data, "download", fake_download)
    assert cached_download("https://example.test/a") == b"payload"
    assert cached_download("https://example.test/a") == b"payload"
    assert len(calls) == 2
