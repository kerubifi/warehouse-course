"""Сервис каталога: товары, склады, складские ячейки."""
import os

from bson import ObjectId
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from pymongo import MongoClient

app = FastAPI(title="Catalog service")
db = MongoClient(os.getenv("MONGO_URL", "mongodb://localhost:27017"))["catalog"]


class Product(BaseModel):
    name: str = Field(min_length=1)
    sku: str = Field(min_length=1)


class Warehouse(BaseModel):
    name: str = Field(min_length=1)


class Cell(BaseModel):
    warehouse_id: str
    code: str = Field(min_length=1)


def to_json(doc):
    doc["id"] = str(doc.pop("_id"))
    return doc


def create(collection, data):
    doc = data.model_dump()
    db[collection].insert_one(doc)
    return to_json(doc)


def get_one(collection, item_id):
    doc = ObjectId.is_valid(item_id) and db[collection].find_one({"_id": ObjectId(item_id)})
    if not doc:
        raise HTTPException(404, "Не найдено")
    return to_json(doc)


@app.post("/products", status_code=201)
def add_product(product: Product):
    if db.products.find_one({"sku": product.sku}):
        raise HTTPException(409, "Товар с таким артикулом уже есть")
    return create("products", product)


@app.get("/products")
def list_products():
    return [to_json(d) for d in db.products.find()]


@app.get("/products/{item_id}")
def get_product(item_id: str):
    return get_one("products", item_id)


@app.post("/warehouses", status_code=201)
def add_warehouse(warehouse: Warehouse):
    return create("warehouses", warehouse)


@app.get("/warehouses")
def list_warehouses():
    return [to_json(d) for d in db.warehouses.find()]


@app.post("/cells", status_code=201)
def add_cell(cell: Cell):
    get_one("warehouses", cell.warehouse_id)
    return create("cells", cell)


@app.get("/cells")
def list_cells():
    return [to_json(d) for d in db.cells.find()]


@app.get("/cells/{item_id}")
def get_cell(item_id: str):
    return get_one("cells", item_id)
