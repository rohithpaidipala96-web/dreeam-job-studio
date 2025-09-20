import pytest
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

# Load main module
MAIN_PATH = Path(__file__).resolve().parents[1] / "main.py"
spec = importlib.util.spec_from_file_location("main", str(MAIN_PATH))
main = importlib.util.module_from_spec(spec)
sys.modules["main"] = main
ns = {}
spec.loader.exec_module(main)


def test_gh_fetch_network_error(monkeypatch):
    class DummyExc(Exception):
        pass

    def fake_get(*args, **kwargs):
        raise main.requests.RequestException("network down")

    monkeypatch.setattr(main.requests, "get", fake_get)
    with pytest.raises(main.requests.RequestException):
        main.gh_fetch("nonexistent")


def test_gh_fetch_caching(monkeypatch):
    calls = {"n": 0}

    def fake_get(url, timeout, headers=None):
        calls["n"] += 1
        # return a simple object with .status_code and .json()
        class R:
            status_code = 200
            def raise_for_status(self):
                return None
            def json(self):
                return {"jobs": [{"title": "A","location": {"name": "X"}, "absolute_url": "u1"}]}
        return R()

    monkeypatch.setattr(main.requests, "get", fake_get)
    # First call
    res1 = main.gh_fetch("foo")
    assert len(res1) == 1
    # Second call should hit cache (calls still 1)
    res2 = main.gh_fetch("foo")
    assert calls["n"] == 1


def test_gh_fetch_404(monkeypatch):
    def fake_get(url, timeout, headers=None):
        class R:
            status_code = 404
            def raise_for_status(self):
                from requests import HTTPError
                raise HTTPError(response=self)
            def json(self):
                return {}
        return R()

    monkeypatch.setattr(main.requests, "get", fake_get)
    res = main.gh_fetch("missing-board")
    assert res == []