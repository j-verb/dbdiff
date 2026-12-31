"""Unit checks plus a real PostgreSQL integration test when a disposable server is supplied."""

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from dbdiff.cli import main
from dbdiff.postgres import (
    PgSnapshot,
    catalog_object,
    compare_pg,
    load_pg_snapshot,
    validate_schemas,
)
from dbdiff.reports import filtered_changes, migration_preview, render_report
from dbdiff.sqlite import SchemaReadError


def test_catalog_identity_and_comparison() -> None:
    a = catalog_object(
        "column",
        {"schema_name": "a.b", "relation_name": "c", "object_name": "d", "data_type": "numeric"},
    )
    b = catalog_object(
        "column",
        {"schema_name": "a", "relation_name": "b.c", "object_name": "d", "data_type": "text"},
    )
    new = catalog_object(
        "column",
        {"schema_name": "a.b", "relation_name": "c", "object_name": "d", "data_type": "integer"},
    )
    result = compare_pg(PgSnapshot((a, b)), PgSnapshot((new,)), "SOURCE", "TARGET")
    assert result.backend == "PostgreSQL"
    assert result.counts == {"added": 0, "removed": 1, "modified": 1}
    assert {c.path for c in result.changes} == {'"a.b".c.d', 'a."b.c".d'}
    assert json.loads(render_report(result, "json"))["backend"] == "PostgreSQL"
    assert "PostgreSQL" in render_report(result, "text")
    preview = migration_preview(result)
    assert all(line.startswith("--") for line in preview.splitlines())
    assert "catalog metadata, not executable DDL" in preview
    assert filtered_changes(result, "columns", "modified")


def test_pg_reference_validation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.delenv("MISSING_PG_DSN", raising=False)
    with pytest.raises(SchemaReadError, match="not set"):
        load_pg_snapshot("MISSING_PG_DSN")
    with pytest.raises(SchemaReadError, match="environment variable names") as error:
        load_pg_snapshot("postgresql://user:secret@localhost/database")
    assert "secret" not in str(error.value)
    assert validate_schemas(("public", "app", "public")) == ("public", "app")
    with pytest.raises(ValueError):
        validate_schemas(("pg_catalog",))
    with pytest.raises(SystemExit):
        main(["--postgres", "postgresql://user:secret@localhost/db", "REF", "--json"])
    assert "secret" not in capsys.readouterr().err


def test_driver_error_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    psycopg = pytest.importorskip("psycopg")
    monkeypatch.setenv("PG_BAD", "password=do-not-disclose")

    def fail(*args, **kwargs):
        raise psycopg.OperationalError("password=do-not-disclose")

    monkeypatch.setattr(psycopg, "connect", fail)
    with pytest.raises(SchemaReadError, match="PG_BAD") as error:
        load_pg_snapshot("PG_BAD")
    assert "do-not-disclose" not in str(error.value)


@pytest.fixture
def pg_databases(monkeypatch: pytest.MonkeyPatch):
    admin_dsn = os.environ.get("DBDIFF_TEST_PG_DSN")
    if not admin_dsn:
        pytest.skip("Set DBDIFF_TEST_PG_DSN to a disposable PostgreSQL admin connection")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    token = uuid4().hex[:12]
    names = [f"dbdiff_{token}_{suffix}" for suffix in ("before", "after", "peer")]
    role = f"dbdiff_ro_{token}"
    password = uuid4().hex
    files = ["postgres_before.sql", "postgres_after.sql", "postgres_before.sql"]
    created = []
    role_created = False
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        try:
            admin.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
            role_created = True
            for name, filename in zip(names, files, strict=True):
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                created.append(name)
                admin_db = make_conninfo(admin_dsn, dbname=name)
                with psycopg.connect(admin_db) as setup:
                    setup.execute((Path(__file__).parents[1] / "examples" / filename).read_text())
                    setup.execute("CREATE SCHEMA extra")
                    setup.execute("CREATE TABLE extra.ignored (id int)")
                    setup.execute("INSERT INTO public.customers (name) VALUES ('private row')")
                    if filename == "postgres_after.sql":
                        setup.execute("ALTER TABLE extra.ignored ADD COLUMN value text")
                        setup.execute("""
                            CREATE FUNCTION public.notify_change() RETURNS trigger
                            LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END; $$;
                            CREATE TRIGGER notify_change BEFORE INSERT ON public.orders
                            FOR EACH ROW EXECUTE FUNCTION public.notify_change()
                        """)
                    setup.execute(
                        sql.SQL("GRANT USAGE ON SCHEMA public, extra TO {}").format(
                            sql.Identifier(role)
                        )
                    )
                dsn = make_conninfo(admin_dsn, dbname=name, user=role, password=password)
                monkeypatch.setenv("PG_" + name.rsplit("_", 1)[1].upper(), dsn)
            yield ("PG_BEFORE", "PG_AFTER", "PG_PEER")
        finally:
            for name in created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            if role_created:
                admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_live_pg_compare_and_read_only(
    pg_databases, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, tmp_path: Path
) -> None:
    import psycopg

    from dbdiff import postgres

    source, target, peer = pg_databases
    with (
        psycopg.connect(os.environ[source]) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("SELECT * FROM public.customers").fetchall()

    # Check the actual transaction characteristics from inside the catalog reader.
    probe = (
        "probe",
        """
        SELECT 'public' AS schema_name,
               current_setting('transaction_read_only') AS read_only,
               current_setting('transaction_isolation') AS isolation
        WHERE 'public' = ANY(%s::text[])
    """,
    )
    monkeypatch.setattr(postgres, "QUERIES", (*postgres.QUERIES, probe))
    before, after = load_pg_snapshot(source), load_pg_snapshot(target)
    read_only = [json.loads(o.detail) for o in before.objects if o.kind == "probe"]
    assert read_only == [{"isolation": "repeatable read", "read_only": "on"}]
    result = compare_pg(before, after, source, target)
    changes = {(c.kind, c.path, c.status) for c in result.changes}
    assert {
        ("column", "public.customers.email", "added"),
        ("column", "public.orders.amount", "modified"),
        ("index", "public.orders.orders_created_idx", "added"),
        ("foreign key", "public.orders.orders_customer_id_fkey", "modified"),
        ("view", "public.order_summary", "modified"),
        ("sequence", "public.batch_number", "modified"),
        ("enum", "public.order_state", "modified"),
        ("trigger", "public.orders.notify_change", "added"),
        ("table", "public.products", "added"),
    } <= changes
    assert not any(c.path.startswith("extra.") for c in result.changes)
    assert "private row" not in render_report(result, "json")
    selected = compare_pg(
        load_pg_snapshot(source, ("extra",)), load_pg_snapshot(target, ("extra",))
    )
    assert any(c.path == "extra.ignored.value" for c in selected.changes)
    assert main(["--postgres", source, target, "--json"]) == 0
    exported = json.loads(capsys.readouterr().out)
    assert exported["source"] == source
    assert exported["backend"] == "PostgreSQL"
    assert os.environ[source] not in json.dumps(exported)
    output = tmp_path / "team.json"
    assert (
        main(
            [
                "--postgres",
                source,
                target,
                "--contributor",
                f"A={target}",
                "--contributor",
                f"B={peer}",
                "--json",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    team = json.loads(output.read_text())
    assert team["backend"] == "PostgreSQL"
    assert team["total_findings"] == len(result.changes)
    assert team["groups"][0]["total"] == team["total_findings"]


def test_postgres_tui() -> None:
    from textual.widgets import DataTable

    from dbdiff.tui import DBDiffApp

    async def exercise() -> None:
        obj = catalog_object("table", {"schema_name": "public", "object_name": "orders"})
        result = compare_pg(PgSnapshot(()), PgSnapshot((obj,)))
        app = DBDiffApp(result)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert "PostgreSQL" in app.sub_title
            assert app.query_one("#changes", DataTable).row_count == 1

    asyncio.run(exercise())
