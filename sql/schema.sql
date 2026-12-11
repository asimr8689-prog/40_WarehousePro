-- WarehousePro star schema (SQLite dialect)
--
-- Dimensional model: one fact table (fact_sales) at the order-line grain,
-- surrounded by conformed dimensions (date, customer, product, store).
-- dim_customer implements Slowly Changing Dimension Type 2 so that
-- historical analysis reflects the customer's attributes AT THE TIME of
-- each sale, not just their current attributes.
--
-- Surrogate keys (INTEGER PRIMARY KEY, warehouse-generated) are used
-- throughout instead of the operational/source system's natural keys,
-- which are retained as *_id "business key" columns for traceability.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- DIMENSION: Date
-- One row per calendar day. Pre-populated by the loader for the full
-- span of dates the pipeline could ever need (source + incremental).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER PRIMARY KEY,   -- surrogate key, format YYYYMMDD
    full_date       TEXT NOT NULL UNIQUE,  -- ISO date 'YYYY-MM-DD'
    day_of_week     INTEGER NOT NULL,      -- 0=Monday .. 6=Sunday
    day_name        TEXT NOT NULL,
    day_of_month    INTEGER NOT NULL,
    month_number    INTEGER NOT NULL,
    month_name      TEXT NOT NULL,
    quarter         INTEGER NOT NULL,
    year            INTEGER NOT NULL,
    is_weekend      INTEGER NOT NULL CHECK (is_weekend IN (0, 1))
);

-- ---------------------------------------------------------------------
-- DIMENSION: Customer (Slowly Changing Dimension Type 2)
-- Each natural customer (customer_id) can have multiple rows here, one
-- per historical "version" of their attributes. Exactly one row per
-- customer_id has is_current = 1 at any time.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key    INTEGER PRIMARY KEY AUTOINCREMENT,  -- surrogate key
    customer_id     INTEGER NOT NULL,                   -- natural/business key
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL,
    city            TEXT NOT NULL,
    state           TEXT NOT NULL,
    segment         TEXT NOT NULL,
    loyalty_tier    TEXT NOT NULL,
    effective_start_date TEXT NOT NULL,   -- ISO date this version became current
    effective_end_date   TEXT,            -- ISO date this version stopped being current (NULL = still current)
    is_current      INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    row_hash        TEXT NOT NULL         -- hash of tracked attributes, used to detect real changes
);
CREATE INDEX IF NOT EXISTS idx_dim_customer_natural ON dim_customer (customer_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_customer_current
    ON dim_customer (customer_id)
    WHERE is_current = 1;

-- ---------------------------------------------------------------------
-- DIMENSION: Product
-- Products are treated as Type 1 (overwrite) in this project: only the
-- current attributes matter for catalog-style reporting.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_product (
    product_key     INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id      INTEGER NOT NULL UNIQUE,  -- natural key
    product_name    TEXT NOT NULL,
    category        TEXT NOT NULL,
    unit_cost       REAL NOT NULL,
    unit_price      REAL NOT NULL
);

-- ---------------------------------------------------------------------
-- DIMENSION: Store / Region
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_store (
    store_key       INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id        INTEGER NOT NULL UNIQUE,  -- natural key
    store_name      TEXT NOT NULL,
    region          TEXT NOT NULL,
    city            TEXT NOT NULL,
    state           TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- FACT: Sales (grain = one row per order line item)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_sales (
    sales_key       INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER NOT NULL,      -- natural key (order)
    order_item_id   INTEGER NOT NULL,      -- natural key (order line), unique per fact row
    date_key        INTEGER NOT NULL,
    customer_key    INTEGER NOT NULL,      -- resolved to the customer's CURRENT dim row as of order_date
    product_key     INTEGER NOT NULL,
    store_key       INTEGER NOT NULL,
    quantity        INTEGER NOT NULL,
    unit_price      REAL NOT NULL,
    discount_pct    REAL NOT NULL DEFAULT 0,
    line_total      REAL NOT NULL,
    order_status    TEXT NOT NULL,
    load_timestamp  TEXT NOT NULL,         -- when this row was loaded (ETL audit trail)
    FOREIGN KEY (date_key)     REFERENCES dim_date (date_key),
    FOREIGN KEY (customer_key) REFERENCES dim_customer (customer_key),
    FOREIGN KEY (product_key)  REFERENCES dim_product (product_key),
    FOREIGN KEY (store_key)    REFERENCES dim_store (store_key),
    UNIQUE (order_item_id)                 -- enforces idempotent / incremental-safe loads
);
CREATE INDEX IF NOT EXISTS idx_fact_sales_date ON fact_sales (date_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_customer ON fact_sales (customer_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_product ON fact_sales (product_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_store ON fact_sales (store_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_order ON fact_sales (order_id);

-- ---------------------------------------------------------------------
-- ETL METADATA: pipeline run log and rejected-record audit trail
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_started_at  TEXT NOT NULL,
    run_finished_at TEXT,
    status          TEXT NOT NULL,         -- 'running' | 'success' | 'failed'
    rows_extracted  INTEGER DEFAULT 0,
    rows_loaded     INTEGER DEFAULT 0,
    rows_rejected   INTEGER DEFAULT 0,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS etl_rejected_records (
    rejected_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          INTEGER NOT NULL,
    source_table    TEXT NOT NULL,
    natural_key     TEXT,
    reason          TEXT NOT NULL,
    raw_row_json    TEXT NOT NULL,
    rejected_at     TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES etl_run_log (run_id)
);
