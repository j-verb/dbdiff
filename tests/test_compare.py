"""Behavioral tests for metadata comparisons and safety."""

import json
import sqlite3
from pathlib import Path

import pytest

from dbdiff.cli import main
from dbdiff.compare import compare_schemas
from dbdiff.demo import demo_databases
from dbdiff.sqlite import SchemaReadError, load_schema


def _db(path: Path, sql: str) -> None:
    with sqlite3.connect(path) as conn:
        conn.executescript(sql)


def test_demo_reports_meaningful_changes() -> None:
    with demo_databases() as (source, target):
        result = compare_schemas(load_schema(source), load_schema(target))
    paths = {(c.status, c.path) for c in result.changes}
    assert ("added", "products") in paths
    assert ("removed", "legacy_orders") in paths
    assert ("added", "customers.email") in paths
    assert ("added", "orders.created_at") in paths
    assert ("added", "orders.idx_orders_created") in paths


def test_identical_schema_has_no_changes(tmp_path: Path) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    for path in (a, b):
        _db(path, "CREATE TABLE x (id INTEGER PRIMARY KEY, name TEXT);")
    assert compare_schemas(load_schema(a), load_schema(b)).changes == ()


def test_column_modification(tmp_path: Path) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    _db(a, "CREATE TABLE x (id INTEGER PRIMARY KEY, amount INTEGER);")
    _db(b, "CREATE TABLE x (id INTEGER PRIMARY KEY, amount REAL NOT NULL);")
    result = compare_schemas(load_schema(a), load_schema(b))
    assert any(
        c.kind == "column" and c.path == "x.amount" and c.status == "modified"
        for c in result.changes
    )


def test_foreign_key_changes_detected(tmp_path: Path) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    _db(
        a, "CREATE TABLE x (id INTEGER PRIMARY KEY);CREATE TABLE y (x_id INTEGER REFERENCES x(id));"
    )
    _db(
        b,
        "CREATE TABLE x (id INTEGER PRIMARY KEY);"
        "CREATE TABLE y (x_id INTEGER REFERENCES x(id) ON DELETE CASCADE);",
    )
    result = compare_schemas(load_schema(a), load_schema(b))
    assert sum(c.kind == "foreign key" for c in result.changes) == 2


def test_missing_file_is_not_created(tmp_path: Path) -> None:
    path = tmp_path / "missing.db"
    with pytest.raises(SchemaReadError):
        load_schema(path)
    assert not path.exists()


def test_quoted_table_names_supported(tmp_path: Path) -> None:
    path = tmp_path / "quotes.db"
    _db(path, 'CREATE TABLE "odd""table" ("x y" TEXT);')
    assert load_schema(path).tables[0].columns[0].name == "x y"


def test_json_mode(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    _db(a, "CREATE TABLE x (id INTEGER);")
    _db(b, "CREATE TABLE x (id INTEGER, label TEXT);")
    assert main([str(a), str(b), "--json"]) == 0
    assert any(c["path"] == "x.label" for c in json.loads(capsys.readouterr().out)["changes"])


def test_application_rows_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "safe.db"
    _db(path, "CREATE TABLE x (id INTEGER); INSERT INTO x VALUES (42);")
    load_schema(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT * FROM x").fetchall() == [(42,)]
