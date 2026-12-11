"""Fact table loader: resolves dimension surrogate keys and loads fact_sales.

Idempotency / incremental-safety strategy: fact_sales.order_item_id has a
UNIQUE constraint (see schema.sql). Before inserting, the loader checks
which order_item_ids already exist in the warehouse and skips them, so
re-running the pipeline on the same source files — or loading an
incremental batch that overlaps with a previous one — never creates
duplicate fact rows.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pandas as pd

from warehousepro.dimensions import resolve_customer_key


def _existing_order_item_ids(conn: sqlite3.Connection) -> set[int]:
    cur = conn.cursor()
    cur.execute("SELECT order_item_id FROM fact_sales")
    return {row["order_item_id"] for row in cur.fetchall()}


def load_fact_sales(conn: sqlite3.Connection, orders: pd.DataFrame, order_items: pd.DataFrame) -> dict:
    """Join validated orders to validated order_items, resolve every
    dimension key, and insert new fact rows only (skip-if-exists).
    """
    stats = {"rows_loaded": 0, "rows_skipped_existing": 0, "rows_unresolved": 0}
    cur = conn.cursor()
    load_ts = datetime.now(timezone.utc).isoformat()

    orders_by_id = orders.set_index("order_id").to_dict(orient="index")
    existing_item_ids = _existing_order_item_ids(conn)

    product_key_cache: dict[int, int] = {}
    store_key_cache: dict[int, int] = {}

    for _, item in order_items.iterrows():
        order_item_id = int(item["order_item_id"])
        if order_item_id in existing_item_ids:
            stats["rows_skipped_existing"] += 1
            continue

        order_id = item["order_id"]
        order = orders_by_id.get(order_id)
        if order is None:
            # Order failed validation / isn't in this batch; skip the item too.
            stats["rows_unresolved"] += 1
            continue

        order_date = order["order_date"]
        date_key = int(order_date.replace("-", ""))
        customer_key = resolve_customer_key(conn, int(order["customer_id"]), order_date)

        product_id = int(item["product_id"])
        if product_id not in product_key_cache:
            cur.execute("SELECT product_key FROM dim_product WHERE product_id = ?", (product_id,))
            row = cur.fetchone()
            product_key_cache[product_id] = row["product_key"] if row else None
        product_key = product_key_cache[product_id]

        store_id = int(order["store_id"])
        if store_id not in store_key_cache:
            cur.execute("SELECT store_key FROM dim_store WHERE store_id = ?", (store_id,))
            row = cur.fetchone()
            store_key_cache[store_id] = row["store_key"] if row else None
        store_key = store_key_cache[store_id]

        if customer_key is None or product_key is None or store_key is None:
            stats["rows_unresolved"] += 1
            continue

        cur.execute(
            """INSERT INTO fact_sales
               (order_id, order_item_id, date_key, customer_key, product_key, store_key,
                quantity, unit_price, discount_pct, line_total, order_status, load_timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order_id, order_item_id, date_key, customer_key, product_key, store_key,
                int(item["quantity"]), float(item["unit_price"]), float(item["discount_pct"]),
                float(item["line_total"]), order["status"], load_ts,
            ),
        )
        stats["rows_loaded"] += 1

    conn.commit()
    return stats
