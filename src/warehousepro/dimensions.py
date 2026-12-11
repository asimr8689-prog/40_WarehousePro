"""Dimension loaders: dim_date, dim_customer (SCD Type 2), dim_product, dim_store.

Dimensions are always loaded before facts (see pipeline.py) so that fact
loading can resolve every natural key to a surrogate key.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date, timedelta

import pandas as pd

_CUSTOMER_TRACKED_FIELDS = ["first_name", "last_name", "email", "city", "state", "segment", "loyalty_tier"]
_CALENDAR = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _row_hash(values: list[str]) -> str:
    return hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------
# dim_date
# ---------------------------------------------------------------------
def load_dim_date(conn: sqlite3.Connection, start: str, end: str) -> int:
    """Populate dim_date for every day in [start, end] that isn't already present."""
    start_d = date.fromisoformat(start)
    end_d = date.fromisoformat(end)
    cur = conn.cursor()
    inserted = 0
    d = start_d
    while d <= end_d:
        date_key = int(d.strftime("%Y%m%d"))
        cur.execute("SELECT 1 FROM dim_date WHERE date_key = ?", (date_key,))
        if cur.fetchone() is None:
            quarter = (d.month - 1) // 3 + 1
            cur.execute(
                """INSERT INTO dim_date
                   (date_key, full_date, day_of_week, day_name, day_of_month,
                    month_number, month_name, quarter, year, is_weekend)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    date_key, d.isoformat(), d.weekday(), _CALENDAR[d.weekday()], d.day,
                    d.month, _MONTHS[d.month - 1], quarter, d.year,
                    1 if d.weekday() >= 5 else 0,
                ),
            )
            inserted += 1
        d += timedelta(days=1)
    conn.commit()
    return inserted


# ---------------------------------------------------------------------
# dim_customer (SCD Type 2)
# ---------------------------------------------------------------------
def load_dim_customer_initial(conn: sqlite3.Connection, customers: pd.DataFrame, default_effective_date: str) -> int:
    """Initial load: insert one current row per customer, skipping any
    customer_id that already has a current row (idempotent / safe to re-run).
    """
    cur = conn.cursor()
    inserted = 0
    for _, row in customers.iterrows():
        customer_id = int(row["customer_id"])
        cur.execute("SELECT 1 FROM dim_customer WHERE customer_id = ? AND is_current = 1", (customer_id,))
        if cur.fetchone() is not None:
            continue
        values = [row[f] for f in _CUSTOMER_TRACKED_FIELDS]
        effective_start = row.get("signup_date") or default_effective_date
        cur.execute(
            """INSERT INTO dim_customer
               (customer_id, first_name, last_name, email, city, state, segment,
                loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1, ?)""",
            (customer_id, *values, effective_start, _row_hash(values)),
        )
        inserted += 1
    conn.commit()
    return inserted


def apply_customer_scd2_updates(conn: sqlite3.Connection, updates: pd.DataFrame) -> dict:
    """Apply a batch of customer attribute changes using SCD Type 2 logic.

    For each update row: if the customer has no current dim row, insert one
    (treats it like a late-arriving initial record). If the current row's
    attributes differ from the incoming ones, close the current row
    (effective_end_date = day before the change, is_current = 0) and insert
    a new current row. If attributes are identical, the update is a no-op
    (idempotent: re-running the same update batch changes nothing further).
    """
    cur = conn.cursor()
    stats = {"new_versions": 0, "unchanged": 0, "new_customers": 0}

    for _, row in updates.iterrows():
        customer_id = int(row["customer_id"])
        change_date = row["change_date"]
        values = [row[f] for f in _CUSTOMER_TRACKED_FIELDS]
        new_hash = _row_hash(values)

        cur.execute(
            "SELECT customer_key, row_hash FROM dim_customer WHERE customer_id = ? AND is_current = 1",
            (customer_id,),
        )
        current = cur.fetchone()

        if current is None:
            cur.execute(
                """INSERT INTO dim_customer
                   (customer_id, first_name, last_name, email, city, state, segment,
                    loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1, ?)""",
                (customer_id, *values, change_date, new_hash),
            )
            stats["new_customers"] += 1
            continue

        if current["row_hash"] == new_hash:
            stats["unchanged"] += 1
            continue

        end_date = (date.fromisoformat(change_date) - timedelta(days=1)).isoformat()
        cur.execute(
            "UPDATE dim_customer SET is_current = 0, effective_end_date = ? WHERE customer_key = ?",
            (end_date, current["customer_key"]),
        )
        cur.execute(
            """INSERT INTO dim_customer
               (customer_id, first_name, last_name, email, city, state, segment,
                loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1, ?)""",
            (customer_id, *values, change_date, new_hash),
        )
        stats["new_versions"] += 1

    conn.commit()
    return stats


def resolve_customer_key(conn: sqlite3.Connection, customer_id: int, as_of_date: str) -> int | None:
    """Resolve the surrogate key for the dim_customer version that was
    effective on as_of_date (point-in-time correct dimension lookup).
    """
    cur = conn.cursor()
    cur.execute(
        """SELECT customer_key FROM dim_customer
           WHERE customer_id = ?
             AND effective_start_date <= ?
             AND (effective_end_date IS NULL OR effective_end_date >= ?)
           ORDER BY effective_start_date DESC LIMIT 1""",
        (customer_id, as_of_date, as_of_date),
    )
    row = cur.fetchone()
    if row:
        return row["customer_key"]
    # Fallback: if no version was effective yet (e.g. order predates the
    # customer's first dim record due to synthetic-data ordering), use the
    # earliest known version so the fact row still links to something valid.
    cur.execute(
        "SELECT customer_key FROM dim_customer WHERE customer_id = ? ORDER BY effective_start_date ASC LIMIT 1",
        (customer_id,),
    )
    row = cur.fetchone()
    return row["customer_key"] if row else None


# ---------------------------------------------------------------------
# dim_product (Type 1 — overwrite in place)
# ---------------------------------------------------------------------
def load_dim_product(conn: sqlite3.Connection, products: pd.DataFrame) -> dict:
    cur = conn.cursor()
    stats = {"inserted": 0, "updated": 0}
    for _, row in products.iterrows():
        product_id = int(row["product_id"])
        cur.execute("SELECT product_key FROM dim_product WHERE product_id = ?", (product_id,))
        existing = cur.fetchone()
        if existing is None:
            cur.execute(
                """INSERT INTO dim_product (product_id, product_name, category, unit_cost, unit_price)
                   VALUES (?, ?, ?, ?, ?)""",
                (product_id, row["product_name"], row["category"], float(row["unit_cost"]), float(row["unit_price"])),
            )
            stats["inserted"] += 1
        else:
            cur.execute(
                """UPDATE dim_product SET product_name = ?, category = ?, unit_cost = ?, unit_price = ?
                   WHERE product_id = ?""",
                (row["product_name"], row["category"], float(row["unit_cost"]), float(row["unit_price"]), product_id),
            )
            stats["updated"] += 1
    conn.commit()
    return stats


# ---------------------------------------------------------------------
# dim_store (Type 1 — overwrite in place)
# ---------------------------------------------------------------------
def load_dim_store(conn: sqlite3.Connection, stores: pd.DataFrame) -> dict:
    cur = conn.cursor()
    stats = {"inserted": 0, "updated": 0}
    for _, row in stores.iterrows():
        store_id = int(row["store_id"])
        cur.execute("SELECT store_key FROM dim_store WHERE store_id = ?", (store_id,))
        existing = cur.fetchone()
        if existing is None:
            cur.execute(
                """INSERT INTO dim_store (store_id, store_name, region, city, state)
                   VALUES (?, ?, ?, ?, ?)""",
                (store_id, row["store_name"], row["region"], row["city"], row["state"]),
            )
            stats["inserted"] += 1
        else:
            cur.execute(
                "UPDATE dim_store SET store_name = ?, region = ?, city = ?, state = ? WHERE store_id = ?",
                (row["store_name"], row["region"], row["city"], row["state"], store_id),
            )
            stats["updated"] += 1
    conn.commit()
    return stats
