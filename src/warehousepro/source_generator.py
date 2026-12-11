"""Generates reproducible synthetic operational ("source system") data.

This simulates what an extract from a retail OLTP system might look like:
plain CSV files with customers, products, stores, orders and order line
items. A fixed random seed (config.RANDOM_SEED) makes every regeneration
identical, which keeps the whole warehouse build reproducible.

Two extra files model realistic warehouse scenarios used later in the
pipeline:

- ``customers_updates.csv``: a batch of *changed* customer attributes
  (city, segment, loyalty tier) for a subset of existing customers,
  arriving as if customers moved/upgraded after the initial load. This is
  what makes Slowly Changing Dimension (SCD) Type 2 tracking meaningful.
- ``orders_incremental.csv`` / ``order_items_incremental.csv``: a later
  batch of new orders (a later date range) used to prove the ETL pipeline
  can be re-run and load only new data without duplicating existing rows.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from warehousepro import config

FIRST_NAMES = [
    "James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda",
    "William", "Elizabeth", "David", "Barbara", "Richard", "Susan", "Joseph", "Jessica",
    "Thomas", "Sarah", "Charles", "Karen", "Ayesha", "Bilal", "Fatima", "Omar",
    "Hamza", "Zainab", "Ahmed", "Sana", "Noah", "Olivia", "Liam", "Emma",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Khan", "Ahmed", "Malik", "Siddiqui", "Hussain", "Butt",
    "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee",
]
CITIES = [
    ("Chicago", "IL"), ("Austin", "TX"), ("Seattle", "WA"), ("Miami", "FL"),
    ("Denver", "CO"), ("Boston", "MA"), ("Phoenix", "AZ"), ("Atlanta", "GA"),
    ("Portland", "OR"), ("Dallas", "TX"), ("San Diego", "CA"), ("Columbus", "OH"),
]
LOYALTY_TIERS = ["Bronze", "Silver", "Gold", "Platinum"]
CUSTOMER_SEGMENTS = ["Budget", "Regular", "Premium"]

PRODUCT_CATEGORIES = {
    "Electronics": ["Headphones", "Smartphone", "Laptop", "Tablet", "Smartwatch", "Camera", "Speaker"],
    "Home & Kitchen": ["Blender", "Cookware Set", "Vacuum Cleaner", "Coffee Maker", "Air Fryer", "Toaster"],
    "Apparel": ["T-Shirt", "Jeans", "Jacket", "Sneakers", "Dress", "Hoodie"],
    "Sports & Outdoors": ["Yoga Mat", "Dumbbell Set", "Tent", "Bicycle Helmet", "Running Shoes"],
    "Beauty & Personal Care": ["Shampoo", "Face Cream", "Perfume", "Electric Razor", "Hair Dryer"],
    "Books": ["Novel", "Cookbook", "Biography", "Children's Book", "Textbook"],
}

REGIONS = ["North", "South", "East", "West"]


@dataclass
class _Customer:
    customer_id: int
    first_name: str
    last_name: str
    email: str
    city: str
    state: str
    segment: str
    loyalty_tier: str
    signup_date: date


def _rng() -> random.Random:
    return random.Random(config.RANDOM_SEED)


def _random_date(rng: random.Random, start: str, end: str) -> date:
    start_d = date.fromisoformat(start)
    end_d = date.fromisoformat(end)
    delta_days = (end_d - start_d).days
    return start_d + timedelta(days=rng.randint(0, delta_days))


def generate_customers(rng: random.Random) -> list[_Customer]:
    customers = []
    for cid in range(1, config.N_CUSTOMERS + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        city, state = rng.choice(CITIES)
        email = f"{first.lower()}.{last.lower()}{cid}@example.com"
        signup = _random_date(rng, config.DATE_RANGE_START, config.DATE_RANGE_END)
        customers.append(
            _Customer(
                customer_id=cid,
                first_name=first,
                last_name=last,
                email=email,
                city=city,
                state=state,
                segment=rng.choice(CUSTOMER_SEGMENTS),
                loyalty_tier=rng.choice(LOYALTY_TIERS),
                signup_date=signup,
            )
        )
    return customers


def write_customers(customers: list[_Customer], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["customer_id", "first_name", "last_name", "email", "city", "state",
             "segment", "loyalty_tier", "signup_date"]
        )
        for c in customers:
            writer.writerow(
                [c.customer_id, c.first_name, c.last_name, c.email, c.city, c.state,
                 c.segment, c.loyalty_tier, c.signup_date.isoformat()]
            )


def write_customer_updates(customers: list[_Customer], rng: random.Random, path: Path) -> None:
    """A later batch of attribute changes for a subset of customers.

    Simulates customers moving cities, changing segment, or being upgraded
    in loyalty tier. This is the data that exercises SCD Type 2 handling:
    the existing dimension row must be closed out and a new current row
    opened, rather than overwritten in place.
    """
    sample = rng.sample(customers, k=min(config.N_CUSTOMER_UPDATES, len(customers)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["customer_id", "first_name", "last_name", "email", "city", "state",
             "segment", "loyalty_tier", "change_date"]
        )
        for c in sample:
            new_city, new_state = rng.choice(CITIES)
            new_segment = rng.choice(CUSTOMER_SEGMENTS)
            new_tier = rng.choice(LOYALTY_TIERS)
            change_date = _random_date(rng, "2026-01-01", "2026-06-30")
            writer.writerow(
                [c.customer_id, c.first_name, c.last_name, c.email, new_city, new_state,
                 new_segment, new_tier, change_date.isoformat()]
            )


def generate_products(rng: random.Random) -> list[dict]:
    products = []
    pid = 1
    categories = list(PRODUCT_CATEGORIES.items())
    while len(products) < config.N_PRODUCTS:
        category, names = rng.choice(categories)
        name = rng.choice(names)
        unit_cost = round(rng.uniform(5, 300), 2)
        margin = rng.uniform(1.2, 2.5)
        unit_price = round(unit_cost * margin, 2)
        products.append(
            {
                "product_id": pid,
                "product_name": f"{name} #{pid}",
                "category": category,
                "unit_cost": unit_cost,
                "unit_price": unit_price,
            }
        )
        pid += 1
    return products


def write_products(products: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)


def generate_stores(rng: random.Random) -> list[dict]:
    stores = []
    for sid in range(1, config.N_STORES + 1):
        city, state = rng.choice(CITIES)
        stores.append(
            {
                "store_id": sid,
                "store_name": f"Store {sid:03d} - {city}",
                "region": rng.choice(REGIONS),
                "city": city,
                "state": state,
            }
        )
    return stores


def write_stores(stores: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(stores[0].keys()))
        writer.writeheader()
        writer.writerows(stores)


def _generate_orders_batch(
    rng: random.Random,
    customers: list[_Customer],
    products: list[dict],
    stores: list[dict],
    start_order_id: int,
    start_item_id: int,
    n_orders: int,
    date_start: str,
    date_end: str,
) -> tuple[list[dict], list[dict], int, int]:
    orders = []
    order_items = []
    order_id = start_order_id
    item_id = start_item_id
    statuses = ["completed", "completed", "completed", "completed", "cancelled", "returned"]

    for _ in range(n_orders):
        customer = rng.choice(customers)
        store = rng.choice(stores)
        order_date = _random_date(rng, date_start, date_end)
        status = rng.choice(statuses)
        n_items = rng.randint(1, 5)
        chosen_products = rng.sample(products, k=min(n_items, len(products)))

        order_total = 0.0
        for product in chosen_products:
            quantity = rng.randint(1, 4)
            unit_price = product["unit_price"]
            # occasional small discount
            discount_pct = rng.choice([0, 0, 0, 5, 10, 15])
            line_total = round(unit_price * quantity * (1 - discount_pct / 100), 2)
            order_total += line_total
            order_items.append(
                {
                    "order_item_id": item_id,
                    "order_id": order_id,
                    "product_id": product["product_id"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount_pct": discount_pct,
                    "line_total": line_total,
                }
            )
            item_id += 1

        orders.append(
            {
                "order_id": order_id,
                "customer_id": customer.customer_id,
                "store_id": store["store_id"],
                "order_date": order_date.isoformat(),
                "status": status,
                "order_total": round(order_total, 2),
            }
        )
        order_id += 1

    return orders, order_items, order_id, item_id


def write_orders(orders: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(orders[0].keys()))
        writer.writeheader()
        writer.writerows(orders)


def write_order_items(order_items: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(order_items[0].keys()))
        writer.writeheader()
        writer.writerows(order_items)


def _inject_data_quality_issues(orders: list[dict], order_items: list[dict], rng: random.Random) -> None:
    """Introduce a handful of realistic bad records so validation/rejection
    logic has something real to catch (not just happy-path data).

    Mutates the lists in place: a couple of orders get an invalid/missing
    customer reference, one order item gets a negative quantity, and one
    gets a zero unit price. These are deliberately rare (<1% of rows).
    """
    if len(orders) > 10:
        bad_order = rng.choice(orders)
        bad_order["customer_id"] = 999999  # references a customer that doesn't exist
    if len(orders) > 20:
        bad_order2 = rng.choice(orders)
        bad_order2["store_id"] = ""  # missing store reference
    if len(order_items) > 10:
        bad_item = rng.choice(order_items)
        bad_item["quantity"] = -2
    if len(order_items) > 20:
        bad_item2 = rng.choice(order_items)
        bad_item2["unit_price"] = 0


def generate_all(raw_dir: Path | None = None) -> None:
    """Generate every source CSV file used by the pipeline, deterministically."""
    raw_dir = raw_dir or config.DATA_RAW_DIR
    rng = _rng()

    customers = generate_customers(rng)
    write_customers(customers, raw_dir / "customers.csv")
    write_customer_updates(customers, rng, raw_dir / "customers_updates.csv")

    products = generate_products(rng)
    write_products(products, raw_dir / "products.csv")

    stores = generate_stores(rng)
    write_stores(stores, raw_dir / "stores.csv")

    orders, order_items, next_order_id, next_item_id = _generate_orders_batch(
        rng, customers, products, stores,
        start_order_id=1, start_item_id=1,
        n_orders=config.N_ORDERS,
        date_start=config.DATE_RANGE_START, date_end=config.DATE_RANGE_END,
    )
    _inject_data_quality_issues(orders, order_items, rng)
    write_orders(orders, raw_dir / "orders.csv")
    write_order_items(order_items, raw_dir / "order_items.csv")

    # A later, incremental batch (new order_id range, later dates) to prove
    # that re-running the pipeline loads only new data.
    inc_orders, inc_items, _, _ = _generate_orders_batch(
        rng, customers, products, stores,
        start_order_id=next_order_id, start_item_id=next_item_id,
        n_orders=config.N_INCREMENTAL_ORDERS,
        date_start=config.INCREMENTAL_RANGE_START, date_end=config.INCREMENTAL_RANGE_END,
    )
    write_orders(inc_orders, raw_dir / "orders_incremental.csv")
    write_order_items(inc_items, raw_dir / "order_items_incremental.csv")


if __name__ == "__main__":
    generate_all()
    print(f"Synthetic source data written to {config.DATA_RAW_DIR}")
