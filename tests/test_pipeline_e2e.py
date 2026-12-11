"""End-to-end warehouse execution: full synthetic data, full pipeline, rerun safety."""

import sqlite3

import pytest

from warehousepro import config, pipeline, source_generator


@pytest.fixture(scope="module")
def generated_raw_data(tmp_path_factory):
    raw_dir = tmp_path_factory.mktemp("raw")
    source_generator.generate_all(raw_dir)
    return raw_dir


@pytest.fixture()
def e2e_db_path(tmp_path):
    return tmp_path / "e2e_warehouse.db"


def _patch_raw_paths(monkeypatch, raw_dir):
    monkeypatch.setattr(config, "CUSTOMERS_CSV", raw_dir / "customers.csv")
    monkeypatch.setattr(config, "CUSTOMERS_UPDATES_CSV", raw_dir / "customers_updates.csv")
    monkeypatch.setattr(config, "PRODUCTS_CSV", raw_dir / "products.csv")
    monkeypatch.setattr(config, "STORES_CSV", raw_dir / "stores.csv")
    monkeypatch.setattr(config, "ORDERS_CSV", raw_dir / "orders.csv")
    monkeypatch.setattr(config, "ORDER_ITEMS_CSV", raw_dir / "order_items.csv")
    monkeypatch.setattr(config, "ORDERS_INCREMENTAL_CSV", raw_dir / "orders_incremental.csv")
    monkeypatch.setattr(config, "ORDER_ITEMS_INCREMENTAL_CSV", raw_dir / "order_items_incremental.csv")


def test_full_pipeline_end_to_end(generated_raw_data, e2e_db_path, tmp_path, monkeypatch):
    _patch_raw_paths(monkeypatch, generated_raw_data)
    reports_dir = tmp_path / "reports"

    result = pipeline.run(incremental=False, db_path=e2e_db_path, reports_dir=reports_dir)

    assert result["status"] == "success"
    assert result["rows_loaded"] > 0
    assert result["scd2_stats"]["new_versions"] > 0

    conn = sqlite3.connect(e2e_db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    for table in ["dim_date", "dim_customer", "dim_product", "dim_store", "fact_sales"]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        assert cur.fetchone()[0] > 0

    # Exactly one current dim_customer row per natural customer_id.
    cur.execute(
        "SELECT customer_id, COUNT(*) c FROM dim_customer WHERE is_current = 1 "
        "GROUP BY customer_id HAVING c > 1"
    )
    assert cur.fetchall() == []
    conn.close()


def test_pipeline_rerun_does_not_duplicate_facts(generated_raw_data, e2e_db_path, tmp_path, monkeypatch):
    _patch_raw_paths(monkeypatch, generated_raw_data)
    reports_dir = tmp_path / "reports"

    first = pipeline.run(incremental=False, db_path=e2e_db_path, reports_dir=reports_dir)
    second = pipeline.run(incremental=False, db_path=e2e_db_path, reports_dir=reports_dir)

    assert first["rows_loaded"] > 0
    assert second["fact_stats"]["rows_loaded"] == 0
    assert second["fact_stats"]["rows_skipped_existing"] == first["rows_loaded"]

    conn = sqlite3.connect(e2e_db_path)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM fact_sales")
    total_after_two_runs = cur.fetchone()[0]
    conn.close()
    assert total_after_two_runs == first["rows_loaded"]


def test_pipeline_incremental_batch_adds_without_duplicating(generated_raw_data, e2e_db_path, tmp_path, monkeypatch):
    _patch_raw_paths(monkeypatch, generated_raw_data)
    reports_dir = tmp_path / "reports"

    initial = pipeline.run(incremental=False, db_path=e2e_db_path, reports_dir=reports_dir)
    incremental = pipeline.run(incremental=True, db_path=e2e_db_path, reports_dir=reports_dir)
    incremental_rerun = pipeline.run(incremental=True, db_path=e2e_db_path, reports_dir=reports_dir)

    assert incremental["fact_stats"]["rows_loaded"] > 0
    assert incremental_rerun["fact_stats"]["rows_loaded"] == 0

    conn = sqlite3.connect(e2e_db_path)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM fact_sales")
    total = cur.fetchone()[0]
    conn.close()
    assert total == initial["rows_loaded"] + incremental["fact_stats"]["rows_loaded"]


def test_pipeline_logs_rejected_records(generated_raw_data, e2e_db_path, tmp_path, monkeypatch):
    _patch_raw_paths(monkeypatch, generated_raw_data)
    reports_dir = tmp_path / "reports"

    result = pipeline.run(incremental=False, db_path=e2e_db_path, reports_dir=reports_dir)
    assert result["rows_rejected"] > 0
    assert result["rejected_report"] is not None
    assert (reports_dir / f"rejected_records_run{result['run_id']}.csv").exists()

    conn = sqlite3.connect(e2e_db_path)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM etl_rejected_records")
    assert cur.fetchone()[0] == result["rows_rejected"]
    conn.close()
