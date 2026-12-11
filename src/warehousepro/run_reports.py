"""Generate example analytical outputs and a warehouse execution report.

Run after the pipeline has loaded data: writes one CSV per analytics
report into reports/, plus a human-readable execution_report.md summarizing
the warehouse state and the most recent ETL run.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from warehousepro import analytics, config, db


def generate_reports(db_path=None, reports_dir=None) -> list[str]:
    db_path = db_path or config.DB_PATH
    reports_dir = reports_dir or config.REPORTS_DIR
    reports_dir.mkdir(parents=True, exist_ok=True)

    conn = db.get_connection(db_path)
    conn.row_factory = sqlite3.Row
    written = []
    for name, func in analytics.ALL_REPORTS.items():
        df = func(conn)
        out_path = reports_dir / f"{name}.csv"
        df.to_csv(out_path, index=False)
        written.append(str(out_path))

    _write_execution_report(conn, reports_dir)
    conn.close()
    return written


def _write_execution_report(conn: sqlite3.Connection, reports_dir) -> None:
    cur = conn.cursor()

    counts = {}
    for table in ["dim_date", "dim_customer", "dim_product", "dim_store", "fact_sales"]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        counts[table] = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM dim_customer WHERE is_current = 1")
    current_customers = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM dim_customer GROUP BY customer_id HAVING COUNT(*) > 1")
    customers_with_history = len(cur.fetchall())

    cur.execute("SELECT * FROM etl_run_log ORDER BY run_id")
    runs = cur.fetchall()

    cur.execute("SELECT ROUND(SUM(line_total), 2) FROM fact_sales WHERE order_status = 'completed'")
    total_revenue = cur.fetchone()[0]

    lines = [
        "# WarehousePro — Execution Report",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Warehouse row counts",
        "",
        "| Table | Rows |",
        "|---|---|",
    ]
    for table, count in counts.items():
        lines.append(f"| {table} | {count:,} |")

    lines += [
        "",
        "## Customer dimension (SCD Type 2)",
        "",
        f"- Current customer records: {current_customers:,}",
        f"- Customers with 2+ historical versions (attribute changes tracked): {customers_with_history:,}",
        "",
        f"## Total completed-order revenue: ${total_revenue:,.2f}",
        "",
        "## ETL run history",
        "",
        "| Run ID | Started | Status | Extracted | Loaded | Rejected | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        notes = (r["notes"] or "").replace("|", "/")
        lines.append(
            f"| {r['run_id']} | {r['run_started_at']} | {r['status']} | "
            f"{r['rows_extracted']} | {r['rows_loaded']} | {r['rows_rejected']} | {notes} |"
        )

    (reports_dir / "execution_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    paths = generate_reports()
    print(f"Wrote {len(paths)} report files plus execution_report.md to {config.REPORTS_DIR}")
