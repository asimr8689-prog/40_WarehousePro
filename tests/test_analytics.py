"""Analytical SQL query functions, exercised against a small hand-built fixture warehouse."""

import pandas as pd

from warehousepro import analytics, dimensions, facts


def _build_fixture_warehouse(conn):
    dimensions.load_dim_date(conn, "2026-01-01", "2026-02-28")
    customers = pd.DataFrame([
        {"customer_id": "1", "first_name": "Alice", "last_name": "A", "email": "a@x.com",
         "city": "City", "state": "ST", "segment": "Premium", "loyalty_tier": "Gold",
         "signup_date": "2026-01-01"},
        {"customer_id": "2", "first_name": "Bob", "last_name": "B", "email": "b@x.com",
         "city": "City", "state": "ST", "segment": "Budget", "loyalty_tier": "Bronze",
         "signup_date": "2026-01-01"},
    ])
    dimensions.load_dim_customer_initial(conn, customers, "2026-01-01")
    products = pd.DataFrame([
        {"product_id": "1", "product_name": "Widget", "category": "Electronics",
         "unit_cost": "1.0", "unit_price": "10.0"},
        {"product_id": "2", "product_name": "Gadget", "category": "Books",
         "unit_cost": "1.0", "unit_price": "20.0"},
    ])
    dimensions.load_dim_product(conn, products)
    stores = pd.DataFrame([
        {"store_id": "1", "store_name": "Store A", "region": "North", "city": "City", "state": "ST"},
    ])
    dimensions.load_dim_store(conn, stores)

    orders = pd.DataFrame([
        {"order_id": "1", "customer_id": "1", "store_id": "1", "order_date": "2026-01-10",
         "status": "completed", "order_total": "10.0"},
        {"order_id": "2", "customer_id": "2", "store_id": "1", "order_date": "2026-02-10",
         "status": "completed", "order_total": "40.0"},
        {"order_id": "3", "customer_id": "1", "store_id": "1", "order_date": "2026-02-15",
         "status": "cancelled", "order_total": "20.0"},
    ])
    items = pd.DataFrame([
        {"order_item_id": "1", "order_id": "1", "product_id": "1", "quantity": "1",
         "unit_price": "10.0", "discount_pct": "0", "line_total": "10.0"},
        {"order_item_id": "2", "order_id": "2", "product_id": "2", "quantity": "2",
         "unit_price": "20.0", "discount_pct": "0", "line_total": "40.0"},
        {"order_item_id": "3", "order_id": "3", "product_id": "1", "quantity": "2",
         "unit_price": "10.0", "discount_pct": "0", "line_total": "20.0"},
    ])
    facts.load_fact_sales(conn, orders, items)


def test_monthly_revenue_trend_excludes_cancelled(conn):
    _build_fixture_warehouse(conn)
    df = analytics.monthly_revenue_trend(conn)
    assert df["revenue"].sum() == 50.0  # excludes the cancelled $20 order
    assert len(df) == 2  # Jan and Feb


def test_revenue_by_product_category(conn):
    _build_fixture_warehouse(conn)
    df = analytics.revenue_by_product_category(conn)
    cats = dict(zip(df["category"], df["revenue"]))
    assert cats["Books"] == 40.0
    assert cats["Electronics"] == 10.0  # the cancelled order's Electronics line is excluded


def test_average_order_value(conn):
    _build_fixture_warehouse(conn)
    df = analytics.average_order_value(conn)
    assert df.iloc[0]["order_count"] == 2
    assert df.iloc[0]["average_order_value"] == 25.0


def test_top_customers_ranks_by_revenue(conn):
    _build_fixture_warehouse(conn)
    df = analytics.top_customers(conn, limit=10)
    assert df.iloc[0]["customer_id"] == 2
    assert df.iloc[0]["lifetime_revenue"] == 40.0


def test_sales_by_store_region(conn):
    _build_fixture_warehouse(conn)
    df = analytics.sales_by_store_region(conn)
    assert df.iloc[0]["region"] == "North"
    assert df.iloc[0]["revenue"] == 50.0


def test_month_over_month_growth_computes_pct_change(conn):
    _build_fixture_warehouse(conn)
    df = analytics.month_over_month_growth(conn)
    assert df.iloc[0]["mom_growth_pct"] != df.iloc[0]["mom_growth_pct"]  # NaN for first period
    assert df.iloc[1]["mom_growth_pct"] == 300.0  # 10 -> 40 is +300%


def test_customer_scd2_history_returns_only_changed_customers(conn):
    _build_fixture_warehouse(conn)
    updates = pd.DataFrame([
        {"customer_id": "1", "first_name": "Alice", "last_name": "A", "email": "a@x.com",
         "city": "NewCity", "state": "ST", "segment": "Premium", "loyalty_tier": "Platinum",
         "change_date": "2026-02-01"},
    ])
    dimensions.apply_customer_scd2_updates(conn, updates)
    df = analytics.customer_scd2_history(conn, limit=10)
    assert set(df["customer_id"]) == {1}
    assert len(df) == 2
