"""SQL tool — executes read-only queries against the SQLite database."""
import sqlite3
import re
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "sample.db"

# Patterns that are never allowed
_BLOCKED = re.compile(
    r"\b(DELETE|DROP|INSERT|UPDATE|ALTER|TRUNCATE|CREATE|REPLACE|ATTACH)\b",
    re.IGNORECASE,
)

# Columns considered PII — never returned raw
_PII_COLUMNS = {"email", "name"}

_SCHEMA = """
Tables in the database:

customers(customer_id, name, email, country, signup_date, churned, churn_date)
  - churned: 1 if the customer has churned, 0 otherwise
  - churn_date: date of churn (TEXT, format YYYY-MM-DD), NULL if not churned

products(product_id, name, category, price)

orders(order_id, customer_id, product_id, order_date, quantity, total_amount, status)
  - status: 'completed', 'returned', or 'pending'

support_tickets(ticket_id, customer_id, reason, status, created_date, resolved_date)
  - reason: 'shipping_delay', 'wrong_item', 'refund_request', 'product_defect', 'account_issue'
  - status: 'open', 'resolved', 'closed'
"""


def get_schema() -> str:
    return _SCHEMA


def run_query(sql: str) -> dict:
    """
    Execute a SELECT query and return rows as a list of dicts.
    Returns {"rows": [...], "error": None} on success,
    or {"rows": [], "error": "<message>"} on failure.
    """
    sql = sql.strip()

    if _BLOCKED.search(sql):
        return {"rows": [], "error": "Blocked: only SELECT queries are allowed."}

    if not sql.upper().startswith("SELECT"):
        return {"rows": [], "error": "Blocked: query must start with SELECT."}

    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(sql)
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()
    except sqlite3.Error as e:
        return {"rows": [], "error": str(e)}

    # Mask PII columns
    for row in rows:
        for col in _PII_COLUMNS:
            if col in row:
                row[col] = "***"

    return {"rows": rows, "error": None}
