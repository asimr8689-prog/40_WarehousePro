"""Extract: read raw synthetic operational CSV files into pandas DataFrames.

Extraction is deliberately dumb — it reads exactly what's on disk with
minimal typing, so that validation/transformation (the next stage) has a
clean place to catch problems instead of silently coercing bad data.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from warehousepro import config


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def extract_customers() -> pd.DataFrame:
    return _read_csv(config.CUSTOMERS_CSV)


def extract_customer_updates() -> pd.DataFrame:
    return _read_csv(config.CUSTOMERS_UPDATES_CSV)


def extract_products() -> pd.DataFrame:
    return _read_csv(config.PRODUCTS_CSV)


def extract_stores() -> pd.DataFrame:
    return _read_csv(config.STORES_CSV)


def extract_orders(incremental: bool = False) -> pd.DataFrame:
    path = config.ORDERS_INCREMENTAL_CSV if incremental else config.ORDERS_CSV
    return _read_csv(path)


def extract_order_items(incremental: bool = False) -> pd.DataFrame:
    path = config.ORDER_ITEMS_INCREMENTAL_CSV if incremental else config.ORDER_ITEMS_CSV
    return _read_csv(path)
