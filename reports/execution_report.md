# WarehousePro — Execution Report

Generated: 2026-11-26T11:43:24.751038+00:00

## Warehouse row counts

| Table | Rows |
|---|---|
| dim_date | 1,186 |
| dim_customer | 459 |
| dim_product | 120 |
| dim_store | 8 |
| fact_sales | 9,712 |

## Customer dimension (SCD Type 2)

- Current customer records: 400
- Customers with 2+ historical versions (attribute changes tracked): 59

## Total completed-order revenue: $4,622,111.68

## ETL run history

| Run ID | Started | Status | Extracted | Loaded | Rejected | Notes |
|---|---|---|---|---|---|---|
| 1 | 2026-11-26T11:43:22.987067+00:00 | success | 12551 | 8957 | 8 | incremental=False; scd2={'new_versions': 59, 'unchanged': 1, 'new_customers': 0}; fact_stats={'rows_loaded': 8957, 'rows_skipped_existing': 0, 'rows_unresolved': 0}; rejected_orders=2; rejected_items=6 |
| 2 | 2026-11-26T11:43:24.120901+00:00 | success | 1593 | 755 | 0 | incremental=True; scd2={'new_versions': 0, 'unchanged': 60, 'new_customers': 0}; fact_stats={'rows_loaded': 755, 'rows_skipped_existing': 0, 'rows_unresolved': 0}; rejected_orders=0; rejected_items=0 |
