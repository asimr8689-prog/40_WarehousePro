"""Surrogate key resolution, fact loading, incremental/rerun safety, validation."""

import pandas as pd

from warehousepro import dimensions, facts, validate


def _seed_minimal_dims(conn):
    dimensions.load_dim_date(conn, "2026-01-01", "2026-01-10")
    customers = pd.DataFrame([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "City", "state": "ST", "segment": "Regular", "loyalty_tier": "Gold",
         "signup_date": "2026-01-01"},
    ])
    dimensions.load_dim_customer_initial(conn, customers, "2026-01-01")
    products = pd.DataFrame([{"product_id": "1", "product_name": "Widget", "category": "Cat",
                               "unit_cost": "1.0", "unit_price": "2.0"}])
    dimensions.load_dim_product(conn, products)
    stores = pd.DataFrame([{"store_id": "1", "store_name": "Store A", "region": "North",
                             "city": "City", "state": "ST"}])
    dimensions.load_dim_store(conn, stores)


def test_load_fact_sales_resolves_keys_and_loads(conn):
    _seed_minimal_dims(conn)
    orders = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-02",
         "status": "completed", "order_total": "4.0"},
    ])
    items = pd.DataFrame([
        {"order_item_id": "1", "order_id": "1", "product_id": "1", "quantity": "2",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "4.0"},
    ])
    stats = facts.load_fact_sales(conn, orders, items)
    assert stats == {"rows_loaded": 1, "rows_skipped_existing": 0, "rows_unresolved": 0}

    cur = conn.cursor()
    cur.execute("SELECT * FROM fact_sales WHERE order_item_id = 1")
    row = cur.fetchone()
    assert row["quantity"] == 2
    assert row["line_total"] == 4.0


def test_load_fact_sales_is_idempotent_on_rerun(conn):
    _seed_minimal_dims(conn)
    orders = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-02",
         "status": "completed", "order_total": "4.0"},
    ])
    items = pd.DataFrame([
        {"order_item_id": "1", "order_id": "1", "product_id": "1", "quantity": "2",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "4.0"},
    ])
    facts.load_fact_sales(conn, orders, items)
    stats_rerun = facts.load_fact_sales(conn, orders, items)
    assert stats_rerun == {"rows_loaded": 0, "rows_skipped_existing": 1, "rows_unresolved": 0}

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM fact_sales")
    assert cur.fetchone()[0] == 1


def test_load_fact_sales_incremental_batch_adds_new_rows_only(conn):
    _seed_minimal_dims(conn)
    orders_batch1 = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-02",
         "status": "completed", "order_total": "4.0"},
    ])
    items_batch1 = pd.DataFrame([
        {"order_item_id": "1", "order_id": "1", "product_id": "1", "quantity": "2",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "4.0"},
    ])
    facts.load_fact_sales(conn, orders_batch1, items_batch1)

    orders_batch2 = pd.DataFrame([
        {"order_id": "2", "customer_id": "1", "store_id": "1", "order_date": "2026-01-03",
         "status": "completed", "order_total": "6.0"},
    ])
    items_batch2 = pd.DataFrame([
        {"order_item_id": "2", "order_id": "2", "product_id": "1", "quantity": "3",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "6.0"},
    ])
    stats = facts.load_fact_sales(conn, orders_batch2, items_batch2)
    assert stats["rows_loaded"] == 1

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM fact_sales")
    assert cur.fetchone()[0] == 2


def test_fact_customer_key_reflects_scd2_version_as_of_order_date(conn):
    _seed_minimal_dims(conn)
    updates = pd.DataFrame([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "NewCity", "state": "NS", "segment": "Premium", "loyalty_tier": "Platinum",
         "change_date": "2026-01-05"},
    ])
    dimensions.apply_customer_scd2_updates(conn, updates)

    orders = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-02",
         "status": "completed", "order_total": "4.0"},
        {"order_id": "2", "customer_id": "1", "store_id": "1", "order_date": "2026-01-06",
         "status": "completed", "order_total": "4.0"},
    ])
    items = pd.DataFrame([
        {"order_item_id": "1", "order_id": "1", "product_id": "1", "quantity": "2",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "4.0"},
        {"order_item_id": "2", "order_id": "2", "product_id": "1", "quantity": "2",
         "unit_price": "2.0", "discount_pct": "0", "line_total": "4.0"},
    ])
    facts.load_fact_sales(conn, orders, items)

    cur = conn.cursor()
    cur.execute(
        "SELECT f.order_id, c.city FROM fact_sales f JOIN dim_customer c ON f.customer_key = c.customer_key "
        "ORDER BY f.order_id"
    )
    rows = cur.fetchall()
    assert rows[0]["city"] == "City"       # before the change
    assert rows[1]["city"] == "NewCity"    # after the change


def test_validate_orders_rejects_unknown_customer_and_missing_store():
    orders = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-02"},
        {"order_id": "2", "customer_id": "999", "store_id": "1", "order_date": "2026-01-02"},
        {"order_id": "3", "customer_id": "1", "store_id": "", "order_date": "2026-01-02"},
    ])
    good, rejected = validate.validate_orders(orders, {"1"}, {"1"})
    assert len(good) == 1
    assert len(rejected) == 2
    assert good.iloc[0]["order_id"] == "1"


def test_validate_order_items_rejects_bad_quantity_and_price():
    items = pd.DataFrame([
        {"order_id": "1", "product_id": "1", "quantity": "2", "unit_price": "2.0"},
        {"order_id": "1", "product_id": "1", "quantity": "-1", "unit_price": "2.0"},
        {"order_id": "1", "product_id": "1", "quantity": "1", "unit_price": "0"},
        {"order_id": "1", "product_id": "999", "quantity": "1", "unit_price": "2.0"},
    ])
    good, rejected = validate.validate_order_items(items, {"1"}, {"1"})
    assert len(good) == 1
    assert len(rejected) == 3
