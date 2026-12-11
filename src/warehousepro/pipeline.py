"""ETL pipeline orchestrator.

Run order (dimensions before facts, as the spec requires):
  1. Extract raw CSVs.
  2. Validate orders / order_items against reference data; bad rows are
     rejected (not loaded) and written to etl_rejected_records + a CSV
     report under reports/.
  3. Load dim_date, dim_customer (initial + SCD2 updates), dim_product,
     dim_store.
  4. Load fact_sales, resolving every dimension surrogate key, skipping
     order_item_ids that already exist (idempotent / incremental-safe).
  5. Record the run in etl_run_log and write a human-readable execution
     report.

Every stage is wrapped in a single SQLite transaction per logical step and
committed as it goes; run() can be called repeatedly (e.g. once for the
initial batch, again for the incremental batch) without corrupting data or
creating duplicates.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from warehousepro import config, db, dimensions, extract, facts, validate


def _log_run_start(conn: sqlite3.Connection) -> int:
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO etl_run_log (run_started_at, status) VALUES (?, 'running')",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.commit()
    return cur.lastrowid


def _log_run_finish(conn: sqlite3.Connection, run_id: int, status: str, extracted: int, loaded: int, rejected: int, notes: str) -> None:
    conn.execute(
        """UPDATE etl_run_log
           SET run_finished_at = ?, status = ?, rows_extracted = ?, rows_loaded = ?, rows_rejected = ?, notes = ?
           WHERE run_id = ?""",
        (datetime.now(timezone.utc).isoformat(), status, extracted, loaded, rejected, notes, run_id),
    )
    conn.commit()


def _record_rejections(conn: sqlite3.Connection, run_id: int, source_table: str, rejected: list[dict]) -> None:
    if not rejected:
        return
    now = datetime.now(timezone.utc).isoformat()
    conn.executemany(
        """INSERT INTO etl_rejected_records (run_id, source_table, natural_key, reason, raw_row_json, rejected_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            (run_id, source_table, r["natural_key"], r["reason"], json.dumps(r["raw_row"]), now)
            for r in rejected
        ],
    )
    conn.commit()


def _write_rejected_report(run_id: int, all_rejected: list[dict], reports_dir: Path) -> Path | None:
    if not all_rejected:
        return None
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"rejected_records_run{run_id}.csv"
    with report_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["source_table", "natural_key", "reason", "raw_row_json"])
        for r in all_rejected:
            writer.writerow([r["source_table"], r["natural_key"], r["reason"], json.dumps(r["raw_row"])])
    return report_path


def run(
    incremental: bool = False,
    db_path: Path | None = None,
    reports_dir: Path | None = None,
) -> dict:
    """Execute one end-to-end pipeline run.

    incremental=False loads the initial customers/products/stores/orders
    batch (and applies the customer_updates batch, which is what exercises
    SCD2). incremental=True loads the orders_incremental/order_items_incremental
    batch instead, simulating a later, independent pipeline run — order_ids
    don't overlap with the initial batch, but running this twice (or
    re-running the initial batch) must not duplicate any fact rows.
    """
    db_path = db_path or config.DB_PATH
    reports_dir = reports_dir or config.REPORTS_DIR

    conn = db.get_connection(db_path)
    db.create_schema(conn)
    run_id = _log_run_start(conn)

    all_rejected: list[dict] = []
    rows_extracted = 0
    rows_loaded = 0

    try:
        # --- Dimensions (always loaded/refreshed first) ---
        customers = extract.extract_customers()
        products = extract.extract_products()
        stores = extract.extract_stores()
        customer_updates = extract.extract_customer_updates()
        rows_extracted += len(customers) + len(products) + len(stores) + len(customer_updates)

        dimensions.load_dim_date(conn, config.DATE_RANGE_START, config.INCREMENTAL_RANGE_END)
        dimensions.load_dim_customer_initial(conn, customers, config.DATE_RANGE_START)
        scd2_stats = dimensions.apply_customer_scd2_updates(conn, customer_updates)
        dimensions.load_dim_product(conn, products)
        dimensions.load_dim_store(conn, stores)

        # --- Extract + validate the fact source data for this run ---
        orders = extract.extract_orders(incremental=incremental)
        order_items = extract.extract_order_items(incremental=incremental)
        rows_extracted += len(orders) + len(order_items)

        valid_customer_ids = set(customers["customer_id"].astype(str))
        valid_store_ids = set(stores["store_id"].astype(str))
        valid_product_ids = set(products["product_id"].astype(str))

        good_orders, rejected_orders = validate.validate_orders(orders, valid_customer_ids, valid_store_ids)
        good_items, rejected_items = validate.validate_order_items(
            order_items, set(good_orders["order_id"].astype(str)), valid_product_ids
        )

        for r in rejected_orders:
            r["source_table"] = "orders"
        for r in rejected_items:
            r["source_table"] = "order_items"
        all_rejected = rejected_orders + rejected_items

        _record_rejections(conn, run_id, "orders", rejected_orders)
        _record_rejections(conn, run_id, "order_items", rejected_items)

        # --- Facts ---
        fact_stats = facts.load_fact_sales(conn, good_orders, good_items)
        rows_loaded = fact_stats["rows_loaded"]

        report_path = _write_rejected_report(run_id, all_rejected, reports_dir)

        notes = (
            f"incremental={incremental}; scd2={scd2_stats}; fact_stats={fact_stats}; "
            f"rejected_orders={len(rejected_orders)}; rejected_items={len(rejected_items)}"
        )
        _log_run_finish(conn, run_id, "success", rows_extracted, rows_loaded, len(all_rejected), notes)

        return {
            "run_id": run_id,
            "status": "success",
            "rows_extracted": rows_extracted,
            "rows_loaded": rows_loaded,
            "rows_rejected": len(all_rejected),
            "scd2_stats": scd2_stats,
            "fact_stats": fact_stats,
            "rejected_report": str(report_path) if report_path else None,
        }
    except Exception as exc:
        _log_run_finish(conn, run_id, "failed", rows_extracted, rows_loaded, len(all_rejected), str(exc))
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    import sys

    inc = "--incremental" in sys.argv
    result = run(incremental=inc)
    print(json.dumps(result, indent=2))
