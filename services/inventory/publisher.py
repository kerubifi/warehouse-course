"""Отправляет операции из MongoDB в RabbitMQ (шаблон Transactional Outbox, упрощённо)."""
import json
import logging
import os
import time

import pika

RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@localhost:5672/")
QUEUE = "warehouse.events"


def to_event(op):
    return {
        "event_id": str(op["_id"]),
        "type": op["type"],
        "at": op["at"].isoformat(),
        "product_id": op["product_id"],
        "quantity": op["quantity"],
    }


def publish_pending(db, send):
    """Отправляет неотправленные операции. Отметка ставится только после отправки."""
    for op in db.operations.find({"sent": {"$ne": True}}).sort("_id", 1).limit(100):
        send(json.dumps(to_event(op)))
        db.operations.update_one({"_id": op["_id"]}, {"$set": {"sent": True}})


def run(db):
    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(RABBIT_URL))
            channel = connection.channel()
            channel.queue_declare(QUEUE, durable=True)
            channel.confirm_delivery()  # брокер подтверждает приём

            def send(body):
                channel.basic_publish("", QUEUE, body, pika.BasicProperties(delivery_mode=2))

            while True:
                publish_pending(db, send)
                connection.sleep(1)
        except Exception:
            logging.exception("Ошибка отправки событий, повтор через 3 с")
            time.sleep(3)
