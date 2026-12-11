"""Star schema creation and foreign-key enforcement."""


def test_all_tables_created(conn):
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = {row["name"] for row in cur.fetchall()}
    expected = {
        "dim_date", "dim_customer", "dim_product", "dim_store", "fact_sales",
        "etl_run_log", "etl_rejected_records",
    }
    assert expected.issubset(tables)


def test_foreign_keys_enforced(conn):
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys")
    assert cur.fetchone()[0] == 1

    # Inserting a fact row that references a non-existent dimension key
    # must fail because of the FOREIGN KEY constraints in schema.sql.
    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        cur.execute(
            """INSERT INTO fact_sales
               (order_id, order_item_id, date_key, customer_key, product_key, store_key,
                quantity, unit_price, discount_pct, line_total, order_status, load_timestamp)
               VALUES (1, 1, 99999999, 99999, 99999, 99999, 1, 1.0, 0, 1.0, 'completed', '2026-01-01')"""
        )


def test_fact_sales_order_item_id_is_unique(conn):
    # Set up one valid dimension row set first.
    conn.execute(
        "INSERT INTO dim_date (date_key, full_date, day_of_week, day_name, day_of_month, "
        "month_number, month_name, quarter, year, is_weekend) VALUES "
        "(20260101, '2026-01-01', 3, 'Thursday', 1, 1, 'January', 1, 2026, 0)"
    )
    conn.execute(
        "INSERT INTO dim_customer (customer_id, first_name, last_name, email, city, state, "
        "segment, loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash) "
        "VALUES (1, 'A', 'B', 'a@b.com', 'City', 'ST', 'Regular', 'Gold', '2026-01-01', NULL, 1, 'hash')"
    )
    conn.execute(
        "INSERT INTO dim_product (product_id, product_name, category, unit_cost, unit_price) "
        "VALUES (1, 'Widget', 'Cat', 1.0, 2.0)"
    )
    conn.execute(
        "INSERT INTO dim_store (store_id, store_name, region, city, state) "
        "VALUES (1, 'Store 1', 'North', 'City', 'ST')"
    )
    conn.commit()

    conn.execute(
        "INSERT INTO fact_sales (order_id, order_item_id, date_key, customer_key, product_key, "
        "store_key, quantity, unit_price, discount_pct, line_total, order_status, load_timestamp) "
        "VALUES (1, 1, 20260101, 1, 1, 1, 1, 2.0, 0, 2.0, 'completed', '2026-01-01')"
    )
    conn.commit()

    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO fact_sales (order_id, order_item_id, date_key, customer_key, product_key, "
            "store_key, quantity, unit_price, discount_pct, line_total, order_status, load_timestamp) "
            "VALUES (2, 1, 20260101, 1, 1, 1, 1, 2.0, 0, 2.0, 'completed', '2026-01-01')"
        )


def test_only_one_current_customer_version_allowed(conn):
    conn.execute(
        "INSERT INTO dim_customer (customer_id, first_name, last_name, email, city, state, "
        "segment, loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash) "
        "VALUES (1, 'A', 'B', 'a@b.com', 'City', 'ST', 'Regular', 'Gold', '2026-01-01', NULL, 1, 'h1')"
    )
    conn.commit()

    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO dim_customer (customer_id, first_name, last_name, email, city, state, "
            "segment, loyalty_tier, effective_start_date, effective_end_date, is_current, row_hash) "
            "VALUES (1, 'A', 'B2', 'a@b.com', 'City2', 'ST', 'Regular', 'Gold', '2026-02-01', NULL, 1, 'h2')"
        )
