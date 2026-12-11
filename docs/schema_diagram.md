# WarehousePro — Star Schema Diagram

```
                              ┌───────────────────────┐
                              │       dim_date         │
                              ├───────────────────────┤
                              │ date_key (PK)          │
                              │ full_date              │
                              │ day_of_week/name       │
                              │ month_number/name      │
                              │ quarter, year          │
                              │ is_weekend             │
                              └───────────▲────────────┘
                                          │
┌─────────────────────────┐              │              ┌─────────────────────────┐
│      dim_customer        │              │              │       dim_product        │
│      (SCD Type 2)        │              │              ├─────────────────────────┤
├─────────────────────────┤              │              │ product_key (PK)         │
│ customer_key (PK)        │              │              │ product_id (natural key) │
│ customer_id (natural key)│              │              │ product_name             │
│ first_name / last_name   │              │              │ category                 │
│ email                    │◄────┐        │        ┌────►│ unit_cost                │
│ city / state             │     │        │        │     │ unit_price               │
│ segment / loyalty_tier   │     │        │        │     └─────────────────────────┘
│ effective_start_date     │     │        │        │
│ effective_end_date       │     │  ┌─────┴────────┴─────┐
│ is_current               │     └──┤     fact_sales       │
│ row_hash                 │        ├─────────────────────┤
└─────────────────────────┘        │ sales_key (PK)        │
                                    │ order_id              │
                                    │ order_item_id (UNIQUE)│
                                    │ date_key (FK)         │
                                    │ customer_key (FK)     │
                                    │ product_key (FK)      │
                                    │ store_key (FK)    ◄───┼────┐
                                    │ quantity              │    │
                                    │ unit_price            │    │
                                    │ discount_pct          │    │
                                    │ line_total            │    │
                                    │ order_status          │    │
                                    │ load_timestamp        │    │
                                    └───────────────────────┘    │
                                                                  │
                                                    ┌─────────────┴───────────┐
                                                    │        dim_store         │
                                                    ├─────────────────────────┤
                                                    │ store_key (PK)           │
                                                    │ store_id (natural key)   │
                                                    │ store_name               │
                                                    │ region                   │
                                                    │ city / state             │
                                                    └─────────────────────────┘
```

## Grain

`fact_sales` is grained at **one row per order line item** (`order_item_id`).
Order-level measures (e.g. order count, average order value) are derived
with `COUNT(DISTINCT order_id)` rather than counting fact rows directly.

## Why Slowly Changing Dimension Type 2 on `dim_customer`

Customers change city, segment and loyalty tier over time. Overwriting
those fields (Type 1) would make historical analysis lie — a sale made
while a customer was "Budget" segment would retroactively count as
"Premium" after an upgrade. Instead, `dim_customer` keeps one row per
*version* of a customer:

- `effective_start_date` / `effective_end_date` bound the period a version
  was accurate.
- `is_current = 1` marks exactly one row per `customer_id` as the latest
  version (enforced by a partial unique index: `uq_dim_customer_current`).
- `fact_sales.customer_key` points at whichever version was current **on
  the order's date**, resolved by `dimensions.resolve_customer_key()`.
- `row_hash` (a hash of the tracked attributes) lets the loader tell a
  genuine attribute change apart from a re-delivered, identical update —
  so re-running the same update batch is a safe no-op.

`dim_product` and `dim_store` use Type 1 (overwrite) since this project
only needs their current attributes for catalog-style reporting.

## Surrogate vs. natural keys

Every dimension has a warehouse-generated surrogate key (`*_key`,
`INTEGER PRIMARY KEY AUTOINCREMENT`) used for all fact-table joins, plus
the original source system's natural key (`*_id`) retained for
traceability and for re-resolving facts during incremental loads.
`fact_sales.order_item_id` is additionally constrained `UNIQUE`, which is
what makes re-running the ETL pipeline safe: a line item that was already
loaded is simply skipped rather than inserted again.
