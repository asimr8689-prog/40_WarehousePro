# WarehousePro — Retail Sales Data Warehouse

A practical, medium-sized Data Engineering portfolio project: an
end-to-end ETL pipeline that transforms synthetic retail operational
data (customers, products, stores, orders, order items) into a
dimensional **star schema** in SQLite, with Slowly Changing Dimension
(SCD) Type 2 customer history, incremental/idempotent loading, data
validation with a rejected-record audit trail, and a set of analytical
SQL queries.

Built with **Python, Pandas, SQL and SQLite**.

## What this project demonstrates

- Dimensional modeling (star schema): conformed dimensions + one fact
  table at the order-line grain.
- **Slowly Changing Dimension Type 2** on `dim_customer`, with
  `effective_start_date` / `effective_end_date` / `is_current`, point-in-
  time surrogate key resolution, and change detection via row hashing.
- Surrogate keys throughout, natural/business keys retained for
  traceability.
- A modular ETL pipeline: extract → validate → load dimensions → load
  facts, with transactions, foreign-key constraints, rejected-record
  reporting, and an `etl_run_log` audit trail.
- **Idempotent / incremental-safe loading**: re-running the pipeline, or
  loading a later incremental batch, never creates duplicate fact rows
  (`fact_sales.order_item_id` is a unique constraint; the loader also
  skip-checks before inserting).
- Analytical SQL covering revenue trends, category/store/customer
  breakdowns, AOV, MoM/YoY growth, and SCD2-aware historical analysis.
- A real, executed test suite (not just happy-path) covering schema
  constraints, dimension/fact loading, SCD2, incremental reruns, and a
  full end-to-end pipeline run on freshly generated synthetic data.

## Project structure

```
40_WarehousePro/
├── src/warehousepro/
│   ├── config.py            # paths, constants, data volumes
│   ├── source_generator.py  # reproducible synthetic source CSVs
│   ├── db.py                 # connection + schema creation
│   ├── extract.py            # read raw CSVs
│   ├── validate.py           # business-rule validation, rejection
│   ├── dimensions.py         # dim loaders incl. SCD Type 2
│   ├── facts.py               # fact loader with key resolution
│   ├── pipeline.py           # ETL orchestrator (extract→validate→load)
│   ├── analytics.py          # analytical queries (pandas DataFrames)
│   └── run_reports.py        # writes example outputs + execution report
├── sql/
│   ├── schema.sql             # full star schema DDL
│   └── analytics_queries.sql # documented raw-SQL analytics queries
├── data/
│   ├── raw/                   # generated synthetic source CSVs
│   └── processed/warehouse.db # the SQLite warehouse (generated)
├── reports/                   # example analytics CSVs + execution report
├── docs/schema_diagram.md     # star schema diagram & design notes
├── tests/                     # pytest suite (30 tests)
├── requirements.txt
└── .gitignore
```

## How to run it

```bash
pip install -r requirements.txt

# 1. Generate reproducible synthetic source data (data/raw/*.csv)
python src/warehousepro/source_generator.py

# 2. Run the ETL pipeline (initial batch: customers, products, stores, orders)
python src/warehousepro/pipeline.py

# 3. Run it again for the incremental batch (a later period of new orders)
python src/warehousepro/pipeline.py --incremental

# 4. Generate example analytical reports + the execution report
python src/warehousepro/run_reports.py

# Run the test suite
pytest -q

# Lint
ruff check .
```

Re-running step 2 or 3 any number of times is safe — the pipeline loads
only genuinely new rows (see "Incremental loading" below).

## Star schema

See [`docs/schema_diagram.md`](docs/schema_diagram.md) for the full
diagram and design rationale. Summary: `fact_sales` (grain: one row per
order line item) joins to `dim_date`, `dim_customer` (SCD2), `dim_product`
and `dim_store`.

## Slowly Changing Dimension Type 2

`dim_customer` tracks history for `city`, `state`, `segment` and
`loyalty_tier`. On each load:

1. A hash of the tracked attributes is compared against the customer's
   current dimension row.
2. If unchanged, nothing happens (idempotent).
3. If changed, the current row is closed (`is_current = 0`,
   `effective_end_date` set to the day before the change) and a new
   current row is inserted.
4. Facts resolve `customer_key` to whichever version was effective **on
   the order's date**, via `dimensions.resolve_customer_key()` — so
   historical revenue is attributed to the customer attributes that were
   actually true at the time of sale.

A partial unique index (`uq_dim_customer_current`) guarantees exactly one
current row per customer at the database level.

## Incremental loading & rerun safety

- `fact_sales.order_item_id` has a `UNIQUE` constraint.
- `facts.load_fact_sales()` checks existing `order_item_id`s before
  inserting and skips rows already loaded.
- The synthetic data includes a separate, later-dated
  `orders_incremental.csv` / `order_items_incremental.csv` batch
  specifically to prove the pipeline can be run again for new data without
  reprocessing or duplicating the original batch.
- `dim_product` / `dim_store` are Type 1 (upsert by natural key); customer
  updates are no-ops when attributes haven't actually changed.

## Data validation & rejected records

`validate.py` checks every order and order item against reference data
(known customer/store/product ids) and basic business rules (positive
quantity/price, required fields) before anything is loaded. The synthetic
data generator deliberately injects a handful of bad records (an unknown
customer reference, a missing store, a negative quantity, a zero price) so
this logic has real failures to catch. Rejected rows are written to the
`etl_rejected_records` table and to a `reports/rejected_records_run<N>.csv`
file with the exact reason and the original raw row.

## Example run (real numbers from an executed run)

| Table | Rows |
|---|---|
| dim_date | 1,186 |
| dim_customer | 459 (400 current + 59 historical versions) |
| dim_product | 120 |
| dim_store | 8 |
| fact_sales | 9,712 |

- Initial batch: 8,957 fact rows loaded, 8 source rows rejected (2 orders,
  6 order items) and logged with reasons.
- Incremental batch: 755 new fact rows loaded; re-running either batch
  loads 0 additional rows (verified by `tests/test_pipeline_e2e.py`).
- Total completed-order revenue: $4,622,111.68.
- 59 customers received a tracked attribute change and now have 2 dim rows
  each (one historical, one current).

Full details are in [`reports/execution_report.md`](reports/execution_report.md)
after running the pipeline; example analytical outputs (monthly revenue
trend, top products/customers, store/region breakdown, MoM/YoY growth,
SCD2 history, etc.) are in `reports/*.csv`.

## Testing

**30/30 tests pass** (`pytest -q`), covering:

- Star schema creation, foreign key enforcement, and the
  one-current-row-per-customer uniqueness constraint.
- Dimension loading (`dim_date`, `dim_product`, `dim_store`) including
  idempotent re-loads and Type-1 updates.
- SCD Type 2: new version creation on real changes, no-op on identical
  updates, late-arriving unknown customers, and point-in-time surrogate
  key resolution.
- Fact loading: key resolution, idempotent reruns, incremental batches,
  and SCD2-correct customer attribution.
- Validation: rejection of unknown references, missing fields, and
  invalid quantities/prices.
- A full end-to-end run on freshly generated synthetic data (not just
  fixtures), including rerun and incremental-rerun duplicate checks, and
  rejected-record logging.

`ruff check .` passes clean with no warnings.

## Known limitations / honest notes

- This is a portfolio/demo project: the synthetic data generator uses a
  fixed random seed so results are reproducible, but volumes (400
  customers, 120 products, ~3,250 orders) are modest by design so the
  whole pipeline runs in seconds.
- `dim_product` and `dim_store` use Type 1 (overwrite) history, not
  SCD2 — only `dim_customer` demonstrates SCD2, per the project scope.
- There is no scheduler/orchestration layer (Airflow, etc.); `pipeline.py`
  is invoked directly or via `--incremental`, which is sufficient to
  demonstrate incremental-load correctness for this project's scope.
