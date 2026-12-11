"""Central configuration: paths and constants used across the pipeline."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"
LOGS_DIR = PROJECT_ROOT / "logs"

DB_PATH = DATA_PROCESSED_DIR / "warehouse.db"
SCHEMA_SQL_PATH = SQL_DIR / "schema.sql"

# Raw synthetic source files (operational "OLTP-style" extracts)
CUSTOMERS_CSV = DATA_RAW_DIR / "customers.csv"
CUSTOMERS_UPDATES_CSV = DATA_RAW_DIR / "customers_updates.csv"
PRODUCTS_CSV = DATA_RAW_DIR / "products.csv"
STORES_CSV = DATA_RAW_DIR / "stores.csv"
ORDERS_CSV = DATA_RAW_DIR / "orders.csv"
ORDER_ITEMS_CSV = DATA_RAW_DIR / "order_items.csv"
ORDERS_INCREMENTAL_CSV = DATA_RAW_DIR / "orders_incremental.csv"
ORDER_ITEMS_INCREMENTAL_CSV = DATA_RAW_DIR / "order_items_incremental.csv"

RANDOM_SEED = 42

# Synthetic data volumes (kept modest so the project runs fast end-to-end)
N_CUSTOMERS = 400
N_PRODUCTS = 120
N_STORES = 8
N_ORDERS = 3000
N_CUSTOMER_UPDATES = 60  # customers who get a changed attribute (triggers SCD2)
N_INCREMENTAL_ORDERS = 250  # a second, later batch used to prove incremental loads

DATE_RANGE_START = "2023-01-01"
DATE_RANGE_END = "2025-12-31"
INCREMENTAL_RANGE_START = "2026-01-01"
INCREMENTAL_RANGE_END = "2026-03-31"

# Monetary / currency assumption, used only for documentation and report labels
CURRENCY = "USD"
