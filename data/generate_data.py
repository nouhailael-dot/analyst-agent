"""Generate synthetic e-commerce SQLite database."""
import sqlite3
import random
from datetime import datetime, timedelta
from faker import Faker

fake = Faker()
random.seed(42)
Faker.seed(42)

DB_PATH = "data/sample.db"

CATEGORIES = ["Electronics", "Clothing", "Home & Garden", "Sports", "Books", "Toys"]
TICKET_REASONS = ["shipping_delay", "wrong_item", "refund_request", "product_defect", "account_issue"]
TICKET_STATUSES = ["open", "resolved", "closed"]


def random_date(start: datetime, end: datetime) -> datetime:
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            customer_id   INTEGER PRIMARY KEY,
            name          TEXT NOT NULL,
            email         TEXT NOT NULL,
            country       TEXT NOT NULL,
            signup_date   TEXT NOT NULL,
            churned       INTEGER NOT NULL DEFAULT 0,  -- 1 if churned
            churn_date    TEXT
        );

        CREATE TABLE IF NOT EXISTS products (
            product_id    INTEGER PRIMARY KEY,
            name          TEXT NOT NULL,
            category      TEXT NOT NULL,
            price         REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id      INTEGER PRIMARY KEY,
            customer_id   INTEGER NOT NULL,
            product_id    INTEGER NOT NULL,
            order_date    TEXT NOT NULL,
            quantity      INTEGER NOT NULL,
            total_amount  REAL NOT NULL,
            status        TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            FOREIGN KEY (product_id)  REFERENCES products(product_id)
        );

        CREATE TABLE IF NOT EXISTS support_tickets (
            ticket_id     INTEGER PRIMARY KEY,
            customer_id   INTEGER NOT NULL,
            reason        TEXT NOT NULL,
            status        TEXT NOT NULL,
            created_date  TEXT NOT NULL,
            resolved_date TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );
    """)


def seed_products(conn: sqlite3.Connection, n: int = 50) -> list[int]:
    products = []
    for i in range(1, n + 1):
        category = random.choice(CATEGORIES)
        price = round(random.uniform(5, 500), 2)
        products.append((i, fake.catch_phrase(), category, price))
    conn.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?)", products
    )
    return [p[0] for p in products]


def seed_customers(conn: sqlite3.Connection, n: int = 300) -> list[int]:
    start = datetime(2023, 1, 1)
    end = datetime(2024, 12, 31)
    customers = []
    for i in range(1, n + 1):
        signup = random_date(start, end)
        churned = 1 if random.random() < 0.25 else 0
        churn_date = None
        if churned:
            churn_date = (signup + timedelta(days=random.randint(30, 300))).strftime("%Y-%m-%d")
            if datetime.strptime(churn_date, "%Y-%m-%d") > end:
                churn_date = None
                churned = 0
        customers.append((
            i,
            fake.name(),
            fake.email(),
            fake.country(),
            signup.strftime("%Y-%m-%d"),
            churned,
            churn_date,
        ))
    conn.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?)", customers
    )
    return [c[0] for c in customers]


def seed_orders(conn: sqlite3.Connection, customer_ids: list[int], product_ids: list[int]) -> None:
    start = datetime(2023, 1, 1)
    end = datetime(2024, 12, 31)
    orders = []
    order_statuses = ["completed", "completed", "completed", "returned", "pending"]
    for i in range(1, 1201):
        cid = random.choice(customer_ids)
        pid = random.choice(product_ids)
        qty = random.randint(1, 5)
        price = conn.execute("SELECT price FROM products WHERE product_id=?", (pid,)).fetchone()[0]
        orders.append((
            i,
            cid,
            pid,
            random_date(start, end).strftime("%Y-%m-%d"),
            qty,
            round(price * qty, 2),
            random.choice(order_statuses),
        ))
    conn.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)", orders
    )


def seed_tickets(conn: sqlite3.Connection, customer_ids: list[int]) -> None:
    start = datetime(2023, 1, 1)
    end = datetime(2024, 12, 31)
    tickets = []
    for i in range(1, 501):
        cid = random.choice(customer_ids)
        created = random_date(start, end)
        status = random.choice(TICKET_STATUSES)
        resolved = None
        if status in ("resolved", "closed"):
            resolved = (created + timedelta(days=random.randint(1, 14))).strftime("%Y-%m-%d")
        tickets.append((
            i,
            cid,
            random.choice(TICKET_REASONS),
            status,
            created.strftime("%Y-%m-%d"),
            resolved,
        ))
    conn.executemany(
        "INSERT INTO support_tickets VALUES (?, ?, ?, ?, ?, ?)", tickets
    )


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    create_schema(conn)
    product_ids = seed_products(conn)
    customer_ids = seed_customers(conn)
    seed_orders(conn, customer_ids, product_ids)
    seed_tickets(conn, customer_ids)
    conn.commit()
    conn.close()
    print(f"Database created at {DB_PATH}")
    print("Tables: customers, products, orders, support_tickets")


if __name__ == "__main__":
    main()
