-- WarehousePro — documented analytical SQL queries
-- These are the raw-SQL equivalents of src/warehousepro/analytics.py,
-- provided so the queries can be run directly in any SQLite client
-- against data/processed/warehouse.db.

-- 1. Monthly revenue trend
SELECT d.year, d.month_number, d.month_name,
       ROUND(SUM(f.line_total), 2) AS revenue,
       COUNT(DISTINCT f.order_id) AS order_count
FROM fact_sales f
JOIN dim_date d ON f.date_key = d.date_key
WHERE f.order_status = 'completed'
GROUP BY d.year, d.month_number
ORDER BY d.year, d.month_number;

-- 2. Revenue by product category
SELECT p.category,
       ROUND(SUM(f.line_total), 2) AS revenue,
       SUM(f.quantity) AS units_sold
FROM fact_sales f
JOIN dim_product p ON f.product_key = p.product_key
WHERE f.order_status = 'completed'
GROUP BY p.category
ORDER BY revenue DESC;

-- 3. Top 10 products by revenue
SELECT p.product_name, p.category,
       ROUND(SUM(f.line_total), 2) AS revenue,
       SUM(f.quantity) AS units_sold
FROM fact_sales f
JOIN dim_product p ON f.product_key = p.product_key
WHERE f.order_status = 'completed'
GROUP BY p.product_id
ORDER BY revenue DESC
LIMIT 10;

-- 4. Sales by store / region
SELECT s.region, s.store_name,
       ROUND(SUM(f.line_total), 2) AS revenue,
       COUNT(DISTINCT f.order_id) AS order_count
FROM fact_sales f
JOIN dim_store s ON f.store_key = s.store_key
WHERE f.order_status = 'completed'
GROUP BY s.store_id
ORDER BY s.region, revenue DESC;

-- 5. Top 10 customers by lifetime revenue (consolidated across SCD2 versions)
SELECT c.customer_id, c.first_name, c.last_name, c.segment, c.loyalty_tier,
       ROUND(SUM(f.line_total), 2) AS lifetime_revenue,
       COUNT(DISTINCT f.order_id) AS order_count
FROM fact_sales f
JOIN dim_customer c ON f.customer_key = c.customer_key
WHERE f.order_status = 'completed'
GROUP BY c.customer_id
ORDER BY lifetime_revenue DESC
LIMIT 10;

-- 6. Average order value
SELECT ROUND(SUM(f.line_total) / COUNT(DISTINCT f.order_id), 2) AS average_order_value,
       COUNT(DISTINCT f.order_id) AS order_count,
       ROUND(SUM(f.line_total), 2) AS total_revenue
FROM fact_sales f
WHERE f.order_status = 'completed';

-- 7. Year-over-year revenue growth
WITH yearly AS (
    SELECT d.year, ROUND(SUM(f.line_total), 2) AS revenue
    FROM fact_sales f
    JOIN dim_date d ON f.date_key = d.date_key
    WHERE f.order_status = 'completed'
    GROUP BY d.year
)
SELECT year, revenue,
       LAG(revenue) OVER (ORDER BY year) AS prior_year_revenue,
       ROUND(
         (revenue - LAG(revenue) OVER (ORDER BY year)) * 100.0
         / LAG(revenue) OVER (ORDER BY year), 2
       ) AS yoy_growth_pct
FROM yearly
ORDER BY year;

-- 8. Customers with more than one dimension version (SCD Type 2 proof) —
--    shows each version's attributes and effective date range.
SELECT customer_id, first_name, last_name, city, state, segment, loyalty_tier,
       effective_start_date, effective_end_date, is_current
FROM dim_customer
WHERE customer_id IN (
    SELECT customer_id FROM dim_customer GROUP BY customer_id HAVING COUNT(*) > 1
)
ORDER BY customer_id, effective_start_date;

-- 9. Revenue by the customer segment that was CURRENT at time of sale
--    (point-in-time correctness made possible by SCD2 — this is NOT the
--    same as joining to only each customer's current segment today).
SELECT c.segment, ROUND(SUM(f.line_total), 2) AS revenue
FROM fact_sales f
JOIN dim_customer c ON f.customer_key = c.customer_key
WHERE f.order_status = 'completed'
GROUP BY c.segment
ORDER BY revenue DESC;

-- 10. Data quality: rejected records from the most recent ETL run
SELECT r.source_table, r.natural_key, r.reason, r.rejected_at
FROM etl_rejected_records r
WHERE r.run_id = (SELECT MAX(run_id) FROM etl_run_log)
ORDER BY r.rejected_at;
