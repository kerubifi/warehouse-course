"""SQL-запросы к ClickHouse."""

# ReplacingMergeTree + FINAL убирают повторно доставленные события
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id String,
    type String,
    at DateTime,
    product_id String,
    quantity UInt32
) ENGINE = ReplacingMergeTree ORDER BY event_id
"""

# Как операция меняет общий остаток (резерв и перемещение его не меняют)
DELTA = "multiIf(type = 'receipt', toInt64(quantity), type IN ('writeoff', 'shipped'), -toInt64(quantity), 0)"
OUT = "type IN ('writeoff', 'shipped')"


def period(days):
    return f"at >= now() - INTERVAL {int(days)} DAY"


def turnover(days):
    """Оборачиваемость: расход за период / текущий остаток."""
    return f"""
    SELECT product_id,
           sumIf(quantity, {OUT} AND {period(days)}) AS consumed,
           sum({DELTA}) AS stock,
           if(stock > 0, round(consumed / stock, 2), NULL) AS turnover
    FROM events FINAL GROUP BY product_id ORDER BY product_id
    """


def deficit(threshold):
    return f"""
    SELECT product_id, sum({DELTA}) AS stock
    FROM events FINAL GROUP BY product_id
    HAVING stock <= {int(threshold)} ORDER BY stock, product_id
    """


def dynamics(days):
    return f"""
    SELECT toString(toDate(at)) AS day,
           sumIf(quantity, type = 'receipt') AS received,
           sumIf(quantity, {OUT}) AS consumed
    FROM events FINAL WHERE {period(days)}
    GROUP BY day ORDER BY day
    """


def forecast(days, horizon):
    """Прогноз: средний расход в день за период, умноженный на горизонт."""
    return f"""
    SELECT product_id,
           sum({DELTA}) AS stock,
           toUInt64(ceil(sumIf(quantity, {OUT} AND {period(days)}) * {int(horizon)} / {int(days)})) AS demand,
           greatest(toInt64(demand) - stock, 0) AS to_order
    FROM events FINAL GROUP BY product_id ORDER BY product_id
    """
