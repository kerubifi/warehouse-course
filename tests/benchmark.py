"""Испытания системы. Запускается внутри контейнера inventory.

python benchmark.py load      - параллельные резервы и время ответа
python benchmark.py recovery  - доставка событий после отказа RabbitMQ или ClickHouse
"""
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CATALOG = os.getenv("CATALOG", "http://catalog:8000")
INVENTORY = os.getenv("INVENTORY", "http://localhost:8000")
ANALYTICS = os.getenv("ANALYTICS", "http://analytics:8000")


def call(url, body=None):
    """Возвращает (код ответа, данные, время в мс)."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, result = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status, result = error.code, None
    except OSError:
        status, result = 0, None
    return status, result, (time.perf_counter() - start) * 1000


def must(url, body):
    status, result, _ = call(url, body)
    if status not in (200, 201):
        sys.exit(f"Ошибка {status}: {url}")
    return result


def prepare():
    """Создаёт отдельный тестовый товар и ячейку."""
    mark = str(int(time.time()))
    product = must(f"{CATALOG}/products", {"name": f"Тест {mark}", "sku": f"TEST-{mark}"})["id"]
    warehouse = must(f"{CATALOG}/warehouses", {"name": f"Тестовый {mark}"})["id"]
    cell = must(f"{CATALOG}/cells", {"warehouse_id": warehouse, "code": "T-01"})["id"]
    return {"product_id": product, "cell_id": cell}


def measure(title, count, threads, request):
    start = time.perf_counter()
    with ThreadPoolExecutor(threads) as pool:
        results = list(pool.map(lambda _: request(), range(count)))
    total = time.perf_counter() - start
    times = sorted(r[2] for r in results)
    print(f"| {title} | {count} | {threads} | {statistics.mean(times):.0f} | "
          f"{times[int(len(times) * 0.95) - 1]:.0f} | {count / total:.0f} |")
    return [r[0] for r in results]


def load():
    item = prepare()
    header = "| Операция | Запросов | Потоков | Среднее, мс | 95%, мс | Запросов/с |"

    print("\n1. Параллельные резервы: на складе 100 шт., 200 заказов по 1 шт.\n")
    must(f"{INVENTORY}/receipts", {**item, "quantity": 100})
    print(header)
    codes = measure("Резерв", 200, 50,
                    lambda: call(f"{INVENTORY}/reservations", {**item, "quantity": 1}))
    stock = call(f"{INVENTORY}/stock?product_id={item['product_id']}")[1][0]
    ok, refused = codes.count(201), codes.count(409)
    print(f"\nУспешно: {ok}, отказов: {refused}, прочих ошибок: {len(codes) - ok - refused}")
    print(f"Свободно: {stock['available']}, в резерве: {stock['reserved']}")
    passed = ok == 100 and refused == 100 and stock["available"] == 0 and stock["reserved"] == 100
    print("РЕЗУЛЬТАТ:", "ПРОЙДЕН" if passed else "НЕ ПРОЙДЕН")

    print("\n2. Время ответа\n\n" + header)
    for threads in (1, 10, 50):
        codes = measure("Поступление", 300, threads,
                        lambda: call(f"{INVENTORY}/receipts", {**item, "quantity": 1}))
        codes += measure("Чтение остатков", 300, threads,
                         lambda: call(f"{INVENTORY}/stock?product_id={item['product_id']}"))
        errors = sum(code not in (200, 201) for code in codes)
        if errors:
            print(f"Ошибок: {errors}")


def recovery():
    item = prepare()
    start = time.time()
    for _ in range(20):
        must(f"{INVENTORY}/receipts", {**item, "quantity": 1})
    print("Склад принял 20 поступлений. Теперь запустите остановленный компонент.")
    while time.time() - start < 300:
        rows = call(f"{ANALYTICS}/deficit?threshold=1000000000")[1] or []
        stock = next((r["stock"] for r in rows if r["product_id"] == item["product_id"]), 0)
        if int(stock) == 20:
            print(f"ПРОЙДЕН: все 20 событий в аналитике через {time.time() - start:.0f} с")
            return
        time.sleep(2)
    print("НЕ ПРОЙДЕН: за 5 минут события не дошли")


if __name__ == "__main__":
    {"load": load, "recovery": recovery}[sys.argv[1]]()
