# Распределённая система управления складскими запасами

Курсовой проект. Python (FastAPI), MongoDB, RabbitMQ, ClickHouse.

## Запуск
    docker compose up --build

- Интерфейс: http://localhost:8080
- Каталог: http://localhost:8001/docs
- Склад: http://localhost:8002/docs
- Аналитика: http://localhost:8003/docs
- RabbitMQ: http://localhost:15672 (guest / guest)

## Тесты
    pip install -r requirements-dev.txt
    python -m pytest
