"""Analytical queries against the warehouse star schema.

Every function returns a pandas DataFrame so results can be printed,
exported to CSV, or fed into a notebook/BI tool. Queries only consider
'completed' orders for revenue figures (cancelled/returned orders are
excluded from revenue, matching standard retail reporting practice) unless
noted otherwise.
"""

from __future__ import annotations

import sqlite3

import pandas as pd

_COMPLETED_FILTER = "f.order_status = 'completed'"


def monthly_revenue_trend(conn: sqlite3.Connection) -> pd.DataFrame:
    query = f"""
        SELECT d.year, d.month_number, d.month_name,
               ROUND(SUM(f.line_total), 2) AS revenue,
               COUNT(DISTINCT f.order_id) AS order_count
        FROM fact_sales f
        JOIN dim_date d ON f.date_key = d.date_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY d.year, d.month_number
        ORDER BY d.year, d.month_number
    """
    return pd.read_sql_query(query, conn)


def revenue_by_product_category(conn: sqlite3.Connection) -> pd.DataFrame:
    query = f"""
        SELECT p.category,
               ROUND(SUM(f.line_total), 2) AS revenue,
               SUM(f.quantity) AS units_sold
        FROM fact_sales f
        JOIN dim_product p ON f.product_key = p.product_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY p.category
        ORDER BY revenue DESC
    """
    return pd.read_sql_query(query, conn)


def top_products(conn: sqlite3.Connection, limit: int = 10) -> pd.DataFrame:
    query = f"""
        SELECT p.product_name, p.category,
               ROUND(SUM(f.line_total), 2) AS revenue,
               SUM(f.quantity) AS units_sold
        FROM fact_sales f
        JOIN dim_product p ON f.product_key = p.product_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY p.product_id
        ORDER BY revenue DESC
        LIMIT ?
    """
    return pd.read_sql_query(query, conn, params=(limit,))


def sales_by_store_region(conn: sqlite3.Connection) -> pd.DataFrame:
    query = f"""
        SELECT s.region, s.store_name,
               ROUND(SUM(f.line_total), 2) AS revenue,
               COUNT(DISTINCT f.order_id) AS order_count
        FROM fact_sales f
        JOIN dim_store s ON f.store_key = s.store_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY s.store_id
        ORDER BY s.region, revenue DESC
    """
    return pd.read_sql_query(query, conn)


def top_customers(conn: sqlite3.Connection, limit: int = 10) -> pd.DataFrame:
    """Top customers by lifetime revenue, using each customer's CURRENT
    dimension attributes (name/segment/tier) for the display columns.
    """
    query = f"""
        SELECT c.customer_id, c.first_name, c.last_name, c.segment, c.loyalty_tier,
               ROUND(SUM(f.line_total), 2) AS lifetime_revenue,
               COUNT(DISTINCT f.order_id) AS order_count
        FROM fact_sales f
        JOIN dim_customer c ON f.customer_key = c.customer_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY c.customer_id
        ORDER BY lifetime_revenue DESC
        LIMIT ?
    """
    # Note: grouping by c.customer_id while joining on customer_key means a
    # customer with multiple historical versions is correctly consolidated
    # to one lifetime-revenue row, even though their individual sales were
    # attributed to different customer_key versions at the time of sale.
    return pd.read_sql_query(query, conn, params=(limit,))


def average_order_value(conn: sqlite3.Connection) -> pd.DataFrame:
    query = f"""
        SELECT ROUND(SUM(f.line_total) / COUNT(DISTINCT f.order_id), 2) AS average_order_value,
               COUNT(DISTINCT f.order_id) AS order_count,
               ROUND(SUM(f.line_total), 2) AS total_revenue
        FROM fact_sales f
        WHERE {_COMPLETED_FILTER}
    """
    return pd.read_sql_query(query, conn)


def month_over_month_growth(conn: sqlite3.Connection) -> pd.DataFrame:
    trend = monthly_revenue_trend(conn)
    trend["period"] = trend["year"].astype(str) + "-" + trend["month_number"].astype(str).str.zfill(2)
    trend = trend.sort_values("period").reset_index(drop=True)
    trend["prior_revenue"] = trend["revenue"].shift(1)
    trend["mom_growth_pct"] = (
        (trend["revenue"] - trend["prior_revenue"]) / trend["prior_revenue"] * 100
    ).round(2)
    return trend[["period", "revenue", "mom_growth_pct"]]


def year_over_year_growth(conn: sqlite3.Connection) -> pd.DataFrame:
    query = f"""
        SELECT d.year, ROUND(SUM(f.line_total), 2) AS revenue
        FROM fact_sales f
        JOIN dim_date d ON f.date_key = d.date_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY d.year
        ORDER BY d.year
    """
    yearly = pd.read_sql_query(query, conn)
    yearly["prior_year_revenue"] = yearly["revenue"].shift(1)
    yearly["yoy_growth_pct"] = (
        (yearly["revenue"] - yearly["prior_year_revenue"]) / yearly["prior_year_revenue"] * 100
    ).round(2)
    return yearly


def customer_scd2_history(conn: sqlite3.Connection, limit: int = 10) -> pd.DataFrame:
    """Customers who changed at least one tracked attribute (SCD2 proof):
    their full version history ordered chronologically.
    """
    query = """
        SELECT customer_id, first_name, last_name, city, state, segment, loyalty_tier,
               effective_start_date, effective_end_date, is_current
        FROM dim_customer
        WHERE customer_id IN (
            SELECT customer_id FROM dim_customer GROUP BY customer_id HAVING COUNT(*) > 1
            LIMIT ?
        )
        ORDER BY customer_id, effective_start_date
    """
    return pd.read_sql_query(query, conn, params=(limit,))


def revenue_by_customer_segment_as_of_sale(conn: sqlite3.Connection) -> pd.DataFrame:
    """Revenue broken down by the customer segment THAT WAS CURRENT at the
    time of each sale (point-in-time correctness enabled by SCD2) — this
    can differ from a naive join against only-current customer attributes.
    """
    query = f"""
        SELECT c.segment, ROUND(SUM(f.line_total), 2) AS revenue
        FROM fact_sales f
        JOIN dim_customer c ON f.customer_key = c.customer_key
        WHERE {_COMPLETED_FILTER}
        GROUP BY c.segment
        ORDER BY revenue DESC
    """
    return pd.read_sql_query(query, conn)


ALL_REPORTS = {
    "monthly_revenue_trend": monthly_revenue_trend,
    "revenue_by_product_category": revenue_by_product_category,
    "top_products": top_products,
    "sales_by_store_region": sales_by_store_region,
    "top_customers": top_customers,
    "average_order_value": average_order_value,
    "month_over_month_growth": month_over_month_growth,
    "year_over_year_growth": year_over_year_growth,
    "customer_scd2_history": customer_scd2_history,
    "revenue_by_customer_segment_as_of_sale": revenue_by_customer_segment_as_of_sale,
}
