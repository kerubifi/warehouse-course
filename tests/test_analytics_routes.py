import sys
from pathlib import Path

from fastapi.testclient import TestClient

ANALYTICS = Path(__file__).parent.parent / "services" / "analytics"
sys.path.insert(0, str(ANALYTICS))


def test_routes_match_frontend(monkeypatch):
    """nginx отрезает /api/analytics, поэтому сервис ждёт пути без префикса."""
    import importlib.util

    path = ANALYTICS / "main.py"
    spec = importlib.util.spec_from_file_location("analytics", path)
    analytics = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(analytics)
    monkeypatch.setattr(analytics, "rows", lambda sql: [])
    client = TestClient(analytics.app)
    for name in ("dynamics", "turnover", "deficit", "forecast"):
        assert client.get(f"/{name}").status_code == 200
