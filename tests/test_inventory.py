import importlib.util
from pathlib import Path

import mongomock
import pytest
from fastapi.testclient import TestClient

path = Path(__file__).parent.parent / "services" / "inventory" / "main.py"
spec = importlib.util.spec_from_file_location("inventory", path)
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)

ITEM = {"product_id": "p1", "cell_id": "c1"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(inventory, "db", mongomock.MongoClient()["test"])
    monkeypatch.setattr(inventory, "check_exists", lambda kind, item_id: None)
    client = TestClient(inventory.app)
    client.post("/receipts", json={**ITEM, "quantity": 10})
    return client


def stock(client, cell="c1"):
    return next(s for s in client.get("/stock").json() if s["cell_id"] == cell)


def test_cannot_reserve_more_than_available(client):
    assert client.post("/reservations", json={**ITEM, "quantity": 7}).status_code == 201
    assert client.post("/reservations", json={**ITEM, "quantity": 7}).status_code == 409
    assert stock(client)["available"] == 3


def test_cancel_returns_stock_only_once(client):
    rid = client.post("/reservations", json={**ITEM, "quantity": 4}).json()["id"]
    assert client.post(f"/reservations/{rid}/cancel").status_code == 200
    assert client.post(f"/reservations/{rid}/cancel").status_code == 409
    assert stock(client)["available"] == 10


def test_ship_removes_reserved(client):
    rid = client.post("/reservations", json={**ITEM, "quantity": 4}).json()["id"]
    client.post(f"/reservations/{rid}/ship")
    assert stock(client)["available"] == 6
    assert stock(client)["reserved"] == 0


def test_transfer(client):
    body = {"product_id": "p1", "from_cell_id": "c1", "to_cell_id": "c2", "quantity": 3}
    assert client.post("/transfers", json=body).status_code == 201
    assert stock(client)["available"] == 7
    assert stock(client, "c2")["available"] == 3
