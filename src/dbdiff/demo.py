"""Temporary reproducible databases for the built-in demo."""

import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def demo_databases() -> Iterator[tuple[str, str]]:
    with tempfile.TemporaryDirectory(prefix="dbdiff-") as temp:
        source, target = Path(temp) / "before.db", Path(temp) / "after.db"
        before = """
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER,
            FOREIGN KEY (customer_id) REFERENCES customers(id));
        CREATE INDEX idx_orders_customer ON orders(customer_id);
        CREATE TABLE legacy_orders (id INTEGER PRIMARY KEY);
        """
        after = """
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL,
            created_at TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE);
        CREATE INDEX idx_orders_customer ON orders(customer_id);
        CREATE INDEX idx_orders_created ON orders(created_at);
        CREATE TABLE products (id INTEGER PRIMARY KEY, price REAL CHECK (price >= 0));
        CREATE TRIGGER audit_orders AFTER INSERT ON orders BEGIN SELECT NEW.id; END;
        """
        for path, sql in ((source, before), (target, after)):
            with sqlite3.connect(path) as conn:
                conn.executescript(sql)
        yield str(source), str(target)
