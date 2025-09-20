import pytest
from fastapi import FastAPI
from httpx import AsyncClient
import importlib.util
import sys
from pathlib import Path

# Load the main module directly so pytest can run tests without package imports
MAIN_PATH = Path(__file__).resolve().parents[1] / "main.py"
spec = importlib.util.spec_from_file_location("main", str(MAIN_PATH))
main = importlib.util.module_from_spec(spec)
sys.modules["main"] = main
spec.loader.exec_module(main)


def test_filter_items_basic():
    items = [
        {"title": "Junior Support Engineer", "location": "Remote", "company": "acme", "link": "1"},
        {"title": "Senior Engineer", "location": "NY", "company": "acme", "link": "2"},
    ]
    filtered = main.filter_items(items, q="support", role=None, quick=None)
    assert len(filtered) == 1
    assert filtered[0]["title"] == "Junior Support Engineer"


@pytest.mark.asyncio
async def test_health_and_companies():
    async with AsyncClient(app=main.app, base_url="http://test") as ac:
        r = await ac.get("/health")
        assert r.status_code == 200
        assert r.json().get("status") == "ok"

        r2 = await ac.get("/feeds/companies")
        assert r2.status_code == 200
        assert isinstance(r2.json(), dict)
