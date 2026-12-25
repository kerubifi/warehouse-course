import importlib.util
import json
from datetime import datetime
from pathlib import Path

import mongomock
import pytest

ROOT = Path(__file__).parent.parent / "services"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = load("publisher", "inventory/publisher.py")


def make_db():
    db = mongomock.MongoClient()["test"]
    db.operations.insert_one(
        {"type": "receipt", "at": datetime(2026, 12, 1), "product_id": "p1", "quantity": 5}
    )
    return db


def test_event_is_sent_once():
    db, sent = make_db(), []
    publisher.publish_pending(db, sent.append)
    publisher.publish_pending(db, sent.append)
    assert len(sent) == 1
    assert json.loads(sent[0])["quantity"] == 5


def test_event_stays_pending_if_broker_fails():
    db = make_db()

    def fail(body):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        publisher.publish_pending(db, fail)
    sent = []
    publisher.publish_pending(db, sent.append)
    assert len(sent) == 1
