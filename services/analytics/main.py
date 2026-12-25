"""Сервис аналитики: читает события из RabbitMQ, пишет в ClickHouse, отдаёт отчёты."""
import json
import logging
import os
import threading
import time
from datetime import datetime

import clickhouse_connect
import pika
from fastapi import FastAPI, Query

import storage

RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@localhost:5672/")
QUEUE = "warehouse.events"
app = FastAPI(title="Analytics service")


def connect():
    client = clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "localhost"),
        username=os.getenv("CLICKHOUSE_USER", "app"),
        password=os.getenv("CLICKHOUSE_PASSWORD", "app"),
    )
    client.command(storage.SCHEMA)
    return client


def save(client, body):
    event = json.loads(body)
    row = [event["event_id"], event["type"], datetime.fromisoformat(event["at"]),
           event["product_id"], event["quantity"]]
    client.insert("events", [row], column_names=["event_id", "type", "at", "product_id", "quantity"])


def consume():
    while True:
        connection = None
        try:
            client = connect()
            connection = pika.BlockingConnection(pika.URLParameters(RABBIT_URL))
            channel = connection.channel()
            channel.queue_declare(QUEUE, durable=True)
            channel.basic_qos(prefetch_count=1)
            # ack только после записи: при сбое сообщение придёт ещё раз
            for method, _, body in channel.consume(QUEUE):
                save(client, body)
                channel.basic_ack(method.delivery_tag)
        except Exception:
            logging.exception("Ошибка чтения событий, повтор через 3 с")
            # закрываем соединение, чтобы неподтверждённое сообщение вернулось в очередь
            if connection and connection.is_open:
                connection.close()
            time.sleep(3)


@app.on_event("startup")
def start_consumer():
    threading.Thread(target=consume, daemon=True).start()


def rows(sql):
    return list(connect().query(sql).named_results())


@app.get("/turnover")
def turnover(days: int = Query(30, ge=1, le=365)):
    return rows(storage.turnover(days))


@app.get("/deficit")
def deficit(threshold: int = Query(5, ge=0)):
    return rows(storage.deficit(threshold))


@app.get("/dynamics")
def dynamics(days: int = Query(30, ge=1, le=365)):
    return rows(storage.dynamics(days))


@app.get("/forecast")
def forecast(days: int = Query(30, ge=1, le=365), horizon: int = Query(7, ge=1, le=365)):
    return rows(storage.forecast(days, horizon))
