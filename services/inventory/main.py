"""Сервис склада: остатки, поступления, резервы, перемещения, списания."""
import os
import threading
from datetime import datetime, timezone

import httpx
from bson import ObjectId
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from pymongo import ASCENDING, MongoClient

app = FastAPI(title="Inventory service")
db = MongoClient(os.getenv("MONGO_URL", "mongodb://localhost:27017"))["inventory"]
CATALOG_URL = os.getenv("CATALOG_URL", "http://localhost:8001")


@app.on_event("startup")
def startup():
    import publisher

    db.stock.create_index([("product_id", ASCENDING), ("cell_id", ASCENDING)], unique=True)
    threading.Thread(target=publisher.run, args=(db,), daemon=True).start()


class Operation(BaseModel):
    product_id: str
    cell_id: str
    quantity: int = Field(gt=0)


class Transfer(BaseModel):
    product_id: str
    from_cell_id: str
    to_cell_id: str
    quantity: int = Field(gt=0)


def check_exists(kind, item_id):
    """Проверяет в каталоге, что товар или ячейка существуют."""
    try:
        response = httpx.get(f"{CATALOG_URL}/{kind}/{item_id}", timeout=3)
    except httpx.HTTPError:
        raise HTTPException(503, "Каталог недоступен")
    if response.status_code == 404:
        raise HTTPException(404, f"Нет такого объекта: {kind}/{item_id}")
    if response.status_code != 200:
        raise HTTPException(503, "Ошибка каталога")


def log(kind, **data):
    """Журнал операций. Отсюда publisher.py отправляет события в RabbitMQ."""
    db.operations.insert_one({"type": kind, "at": datetime.now(timezone.utc), **data})


def add_stock(product_id, cell_id, quantity):
    db.stock.update_one(
        {"product_id": product_id, "cell_id": cell_id},
        {"$inc": {"available": quantity}, "$setOnInsert": {"reserved": 0}},
        upsert=True,
    )


def take_stock(product_id, cell_id, quantity, reserve=False):
    """Атомарно уменьшает свободный остаток. Не даёт уйти в минус."""
    change = {"available": -quantity}
    if reserve:
        change["reserved"] = quantity
    result = db.stock.update_one(
        {"product_id": product_id, "cell_id": cell_id, "available": {"$gte": quantity}},
        {"$inc": change},
    )
    if result.modified_count == 0:
        raise HTTPException(409, "Недостаточно товара")


@app.get("/stock")
def get_stock(product_id: str | None = None):
    query = {"product_id": product_id} if product_id else {}
    return list(db.stock.find(query, {"_id": 0}))


@app.post("/receipts", status_code=201)
def receipt(op: Operation):
    check_exists("products", op.product_id)
    check_exists("cells", op.cell_id)
    add_stock(op.product_id, op.cell_id, op.quantity)
    log("receipt", **op.model_dump())
    return {"status": "ok"}


@app.post("/writeoffs", status_code=201)
def writeoff(op: Operation):
    take_stock(op.product_id, op.cell_id, op.quantity)
    log("writeoff", **op.model_dump())
    return {"status": "ok"}


@app.post("/transfers", status_code=201)
def transfer(t: Transfer):
    check_exists("cells", t.to_cell_id)
    take_stock(t.product_id, t.from_cell_id, t.quantity)
    add_stock(t.product_id, t.to_cell_id, t.quantity)
    log("transfer", **t.model_dump())
    return {"status": "ok"}


@app.post("/reservations", status_code=201)
def reserve(op: Operation):
    take_stock(op.product_id, op.cell_id, op.quantity, reserve=True)
    doc = {**op.model_dump(), "status": "active"}
    db.reservations.insert_one(doc)
    log("reserve", **op.model_dump())
    return {"id": str(doc["_id"]), "status": "active"}


def close_reservation(reservation_id, status):
    # Смена статуса атомарна: один резерв нельзя закрыть дважды
    doc = ObjectId.is_valid(reservation_id) and db.reservations.find_one_and_update(
        {"_id": ObjectId(reservation_id), "status": "active"},
        {"$set": {"status": status}},
    )
    if not doc:
        raise HTTPException(409, "Активный резерв не найден")
    change = {"reserved": -doc["quantity"]}
    if status == "cancelled":
        change["available"] = doc["quantity"]
    db.stock.update_one(
        {"product_id": doc["product_id"], "cell_id": doc["cell_id"]}, {"$inc": change}
    )
    log(status, product_id=doc["product_id"], cell_id=doc["cell_id"], quantity=doc["quantity"])
    return {"id": reservation_id, "status": status}


@app.post("/reservations/{reservation_id}/cancel")
def cancel(reservation_id: str):
    return close_reservation(reservation_id, "cancelled")


@app.post("/reservations/{reservation_id}/ship")
def ship(reservation_id: str):
    return close_reservation(reservation_id, "shipped")


@app.get("/reservations")
def list_reservations():
    return [{"id": str(d.pop("_id")), **d} for d in db.reservations.find({"status": "active"})]
