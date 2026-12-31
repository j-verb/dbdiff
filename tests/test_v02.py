"""Regression coverage for v0.2 metadata, exports and the terminal UI."""

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input, Select, Tabs

from dbdiff.cli import main
from dbdiff.compare import check_expressions, compare_schemas
from dbdiff.demo import demo_databases
from dbdiff.reports import filtered_changes, migration_preview, render_report, write_report
from dbdiff.sqlite import SchemaReadError, load_schema
from dbdiff.tui import DBDiffApp


def create(path: Path, sql: str) -> None:
    with sqlite3.connect(path) as conn:
        conn.executescript(sql)


def test_constraints_and_trigger(tmp_path: Path) -> None:
    a, b = tmp_path / "before.db", tmp_path / "after.db"
    create(a, "CREATE TABLE t (a INT, b TEXT, PRIMARY KEY(a,b), CHECK(a > 0));")
    create(
        b,
        """
        CREATE TABLE t (a INT, b TEXT UNIQUE, c TEXT, PRIMARY KEY(b,a), CHECK(a > 2));
        CREATE TRIGGER audit AFTER INSERT ON t BEGIN SELECT NEW.a; END;
    """,
    )
    result = compare_schemas(load_schema(a), load_schema(b))
    kinds = {(c.kind, c.status) for c in result.changes}
    assert {
        ("check", "added"),
        ("check", "removed"),
        ("unique", "added"),
        ("primary key", "modified"),
        ("trigger", "added"),
        ("table SQL", "modified"),
        ("column", "added"),
    } <= kinds


def test_nested_check_and_quoted_text() -> None:
    checks = check_expressions(
        "CREATE TABLE t (a TEXT DEFAULT 'CHECK(fake)', b INT "
        "CHECK (length(a) > 1 AND b IN (1,2)), /* CHECK (fake) */ c TEXT)"
    )
    assert len(checks) == 1
    assert "length ( a )" in next(iter(checks))


def test_mixed_foreign_key_references(tmp_path: Path) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    create(a, "CREATE TABLE p (id INT PRIMARY KEY); CREATE TABLE t (x INT);")
    create(
        b,
        "CREATE TABLE p (id INT PRIMARY KEY); CREATE TABLE t (x INT, "
        "FOREIGN KEY(x) REFERENCES p, FOREIGN KEY(x) REFERENCES p(id));",
    )
    result = compare_schemas(load_schema(a), load_schema(b))
    assert sum(c.kind == "foreign key" and c.status == "added" for c in result.changes) == 2


def test_new_table_index_and_special_name(tmp_path: Path) -> None:
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    create(a, "CREATE TABLE q (x INT);")
    create(
        b,
        "CREATE TABLE q (x INT); CREATE TABLE sqliteX (x INT); CREATE INDEX ix ON sqliteX(x DESC);",
    )
    result = compare_schemas(load_schema(a), load_schema(b))
    assert {c.path for c in result.changes} >= {"sqliteX", "sqliteX.ix"}


def test_wal_snapshot_rejected(tmp_path: Path) -> None:
    path = tmp_path / "wal.db"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE t(id INT)")
        conn.commit()
        with pytest.raises(SchemaReadError, match="journal/WAL"):
            load_schema(path)


def test_reports_filters_and_non_executable_preview(tmp_path: Path) -> None:
    with demo_databases() as (a, b):
        result = compare_schemas(load_schema(a), load_schema(b))
        assert filtered_changes(result, "columns", "added", "EMAIL")
        assert not filtered_changes(result, "indexes", "removed", "EMAIL")
        preview = migration_preview(result)
        assert all(line.startswith("--") for line in preview.splitlines())
        assert "CREATE TABLE products" in preview
        assert "Manual review required" in preview
        # Even if accidentally passed to SQLite, the preview has no SQL effects.
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(preview)
            assert conn.execute("SELECT name FROM sqlite_schema").fetchall() == []
        for fmt in ("text", "markdown", "json", "migration"):
            path = tmp_path / fmt
            write_report(str(path), result, fmt)
            assert path.read_text() == render_report(result, fmt)
            with pytest.raises(FileExistsError):
                write_report(str(path), result, fmt)
        original = Path(a).read_bytes()
        with pytest.raises(FileExistsError):
            write_report(a, result, "json")
        assert Path(a).read_bytes() == original


def test_cli_demo_and_output(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["source"] == "demo/before.db"
    path = tmp_path / "report.md"
    assert main(["--format", "markdown", "--output", str(path)]) == 0
    assert main(["--format", "markdown", "--output", str(path)]) == 2
    assert path.read_text().startswith("# DBDiff")


def test_tui_tabs_filter_and_export(tmp_path: Path) -> None:
    async def exercise() -> None:
        with demo_databases() as (a, b):
            result = compare_schemas(load_schema(a), load_schema(b))
            app = DBDiffApp(result)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                table = app.query_one("#changes", DataTable)
                assert table.row_count == len(result.changes)
                tabs = app.query_one(Tabs)
                tabs.active = "columns"
                await pilot.pause()
                app.query_one("#status", Select).value = "added"
                app.query_one("#search", Input).value = "email"
                await pilot.pause()
                assert table.row_count == 1
                assert app.visible_changes[0].path == "customers.email"
                app.query_one("#search", Input).value = ""
                app.query_one("#status", Select).value = "all"
                tabs.active = "sql"
                await pilot.pause()
                assert app.query_one("#unified").display
                tabs.active = "migration"
                await pilot.pause()
                assert app.query_one("#special").display
                tabs.active = "export"
                await pilot.pause()
                path = tmp_path / "tui.json"
                field = app.query_one("#export-path", Input)
                field.value = str(path)
                field.focus()
                await pilot.press("enter")
                await pilot.pause()
                assert json.loads(path.read_text())["changes"]

    asyncio.run(exercise())
