"""Dimension and fact loading, surrogate key resolution, SCD Type 2."""

import pandas as pd

from warehousepro import dimensions


def _customers_df(rows):
    return pd.DataFrame(rows)


def test_load_dim_date_populates_full_range(conn):
    inserted = dimensions.load_dim_date(conn, "2026-01-01", "2026-01-05")
    assert inserted == 5
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dim_date")
    assert cur.fetchone()[0] == 5


def test_load_dim_date_is_idempotent(conn):
    dimensions.load_dim_date(conn, "2026-01-01", "2026-01-05")
    second_pass_inserted = dimensions.load_dim_date(conn, "2026-01-01", "2026-01-05")
    assert second_pass_inserted == 0


def test_dim_product_insert_then_update(conn):
    products = pd.DataFrame([{"product_id": "1", "product_name": "Widget", "category": "Cat",
                               "unit_cost": "1.0", "unit_price": "2.0"}])
    stats = dimensions.load_dim_product(conn, products)
    assert stats == {"inserted": 1, "updated": 0}

    products2 = pd.DataFrame([{"product_id": "1", "product_name": "Widget v2", "category": "Cat",
                                "unit_cost": "1.5", "unit_price": "2.5"}])
    stats2 = dimensions.load_dim_product(conn, products2)
    assert stats2 == {"inserted": 0, "updated": 1}

    cur = conn.cursor()
    cur.execute("SELECT product_name, unit_price FROM dim_product WHERE product_id = 1")
    row = cur.fetchone()
    assert row["product_name"] == "Widget v2"
    assert row["unit_price"] == 2.5


def test_dim_store_insert_then_update(conn):
    stores = pd.DataFrame([{"store_id": "1", "store_name": "Store A", "region": "North",
                             "city": "City", "state": "ST"}])
    stats = dimensions.load_dim_store(conn, stores)
    assert stats == {"inserted": 1, "updated": 0}
    stats2 = dimensions.load_dim_store(conn, stores)
    assert stats2 == {"inserted": 0, "updated": 1}


def test_customer_initial_load_is_idempotent(conn):
    customers = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "City", "state": "ST", "segment": "Regular", "loyalty_tier": "Gold",
         "signup_date": "2025-01-01"},
    ])
    inserted = dimensions.load_dim_customer_initial(conn, customers, "2025-01-01")
    assert inserted == 1
    inserted_again = dimensions.load_dim_customer_initial(conn, customers, "2025-01-01")
    assert inserted_again == 0

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dim_customer WHERE customer_id = 1")
    assert cur.fetchone()[0] == 1


def test_scd2_creates_new_version_on_real_change(conn):
    customers = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "OldCity", "state": "OS", "segment": "Regular", "loyalty_tier": "Gold",
         "signup_date": "2025-01-01"},
    ])
    dimensions.load_dim_customer_initial(conn, customers, "2025-01-01")

    updates = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "NewCity", "state": "NS", "segment": "Premium", "loyalty_tier": "Platinum",
         "change_date": "2026-03-01"},
    ])
    stats = dimensions.apply_customer_scd2_updates(conn, updates)
    assert stats["new_versions"] == 1
    assert stats["unchanged"] == 0

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dim_customer WHERE customer_id = 1")
    assert cur.fetchone()[0] == 2

    cur.execute("SELECT city, is_current, effective_end_date FROM dim_customer "
                "WHERE customer_id = 1 ORDER BY effective_start_date")
    rows = cur.fetchall()
    assert rows[0]["city"] == "OldCity"
    assert rows[0]["is_current"] == 0
    assert rows[0]["effective_end_date"] == "2026-02-28"
    assert rows[1]["city"] == "NewCity"
    assert rows[1]["is_current"] == 1
    assert rows[1]["effective_end_date"] is None


def test_scd2_no_op_when_attributes_unchanged(conn):
    customers = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "City", "state": "ST", "segment": "Regular", "loyalty_tier": "Gold",
         "signup_date": "2025-01-01"},
    ])
    dimensions.load_dim_customer_initial(conn, customers, "2025-01-01")

    identical_update = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "City", "state": "ST", "segment": "Regular", "loyalty_tier": "Gold",
         "change_date": "2026-03-01"},
    ])
    stats = dimensions.apply_customer_scd2_updates(conn, identical_update)
    assert stats["unchanged"] == 1
    assert stats["new_versions"] == 0

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dim_customer WHERE customer_id = 1")
    assert cur.fetchone()[0] == 1


def test_scd2_update_for_unknown_customer_creates_record(conn):
    updates = _customers_df([
        {"customer_id": "99", "first_name": "Z", "last_name": "Y", "email": "z@y.com",
         "city": "City", "state": "ST", "segment": "Regular", "loyalty_tier": "Gold",
         "change_date": "2026-03-01"},
    ])
    stats = dimensions.apply_customer_scd2_updates(conn, updates)
    assert stats["new_customers"] == 1


def test_resolve_customer_key_point_in_time(conn):
    customers = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "OldCity", "state": "OS", "segment": "Regular", "loyalty_tier": "Gold",
         "signup_date": "2025-01-01"},
    ])
    dimensions.load_dim_customer_initial(conn, customers, "2025-01-01")
    updates = _customers_df([
        {"customer_id": "1", "first_name": "A", "last_name": "B", "email": "a@b.com",
         "city": "NewCity", "state": "NS", "segment": "Premium", "loyalty_tier": "Platinum",
         "change_date": "2026-03-01"},
    ])
    dimensions.apply_customer_scd2_updates(conn, updates)

    cur = conn.cursor()

    key_before = dimensions.resolve_customer_key(conn, 1, "2025-06-01")
    cur.execute("SELECT city FROM dim_customer WHERE customer_key = ?", (key_before,))
    assert cur.fetchone()["city"] == "OldCity"

    key_after = dimensions.resolve_customer_key(conn, 1, "2026-06-01")
    cur.execute("SELECT city FROM dim_customer WHERE customer_key = ?", (key_after,))
    assert cur.fetchone()["city"] == "NewCity"
