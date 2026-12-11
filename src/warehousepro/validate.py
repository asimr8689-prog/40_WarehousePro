"""Validation: check extracted records against business rules before load.

Each validate_* function takes a DataFrame plus whatever reference data is
needed to check referential integrity (e.g. valid customer ids), and
returns (good_df, rejected_rows) where rejected_rows is a list of dicts
describing exactly what was wrong and with the offending raw row attached,
ready to be written to the etl_rejected_records audit table.
"""

from __future__ import annotations

import pandas as pd


def _reject(row: pd.Series, reason: str) -> dict:
    return {
        "natural_key": str(row.get("order_id", row.get("customer_id", ""))),
        "reason": reason,
        "raw_row": row.to_dict(),
    }


def validate_orders(orders: pd.DataFrame, valid_customer_ids: set[str], valid_store_ids: set[str]) -> tuple[pd.DataFrame, list[dict]]:
    rejected: list[dict] = []
    keep_mask = []

    for _, row in orders.iterrows():
        reasons = []
        if not str(row.get("order_id", "")).strip():
            reasons.append("missing order_id")
        if str(row.get("customer_id", "")).strip() not in valid_customer_ids:
            reasons.append(f"unknown customer_id '{row.get('customer_id')}'")
        if not str(row.get("store_id", "")).strip():
            reasons.append("missing store_id")
        elif str(row.get("store_id", "")).strip() not in valid_store_ids:
            reasons.append(f"unknown store_id '{row.get('store_id')}'")
        if not str(row.get("order_date", "")).strip():
            reasons.append("missing order_date")

        if reasons:
            rejected.append(_reject(row, "; ".join(reasons)))
            keep_mask.append(False)
        else:
            keep_mask.append(True)

    good = orders[pd.Series(keep_mask, index=orders.index)].copy()
    return good, rejected


def validate_order_items(items: pd.DataFrame, valid_order_ids: set[str], valid_product_ids: set[str]) -> tuple[pd.DataFrame, list[dict]]:
    rejected: list[dict] = []
    keep_mask = []

    for _, row in items.iterrows():
        reasons = []
        if str(row.get("order_id", "")).strip() not in valid_order_ids:
            reasons.append(f"order_item references unknown/rejected order_id '{row.get('order_id')}'")
        if str(row.get("product_id", "")).strip() not in valid_product_ids:
            reasons.append(f"unknown product_id '{row.get('product_id')}'")
        try:
            qty = int(row.get("quantity", 0))
            if qty <= 0:
                reasons.append(f"non-positive quantity '{row.get('quantity')}'")
        except (ValueError, TypeError):
            reasons.append(f"invalid quantity '{row.get('quantity')}'")
        try:
            price = float(row.get("unit_price", 0))
            if price <= 0:
                reasons.append(f"non-positive unit_price '{row.get('unit_price')}'")
        except (ValueError, TypeError):
            reasons.append(f"invalid unit_price '{row.get('unit_price')}'")

        if reasons:
            rejected.append(_reject(row, "; ".join(reasons)))
            keep_mask.append(False)
        else:
            keep_mask.append(True)

    good = items[pd.Series(keep_mask, index=items.index)].copy()
    return good, rejected
