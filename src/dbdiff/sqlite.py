"""Inspect SQLite catalog metadata from stable database snapshots."""

import sqlite3
from pathlib import Path

from .model import Column, ForeignKey, Index, Schema, Table, View


class SchemaReadError(ValueError):
    """Cannot inspect supplied database."""


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _foreign_keys(conn: sqlite3.Connection, table: str) -> tuple[ForeignKey, ...]:
    groups: dict[int, list[sqlite3.Row]] = {}
    for row in conn.execute(f"PRAGMA foreign_key_list({_ident(table)})"):
        groups.setdefault(row["id"], []).append(row)
    keys = []
    for key_id, rows in sorted(groups.items()):
        rows.sort(key=lambda row: row["seq"])
        first = rows[0]
        keys.append(
            ForeignKey(
                id=key_id,
                target_table=first["table"],
                from_columns=tuple(row["from"] for row in rows),
                to_columns=tuple(row["to"] for row in rows),
                on_update=first["on_update"],
                on_delete=first["on_delete"],
                match=first["match"],
            )
        )
    return tuple(keys)


def _indexes(conn: sqlite3.Connection, table: str) -> tuple[Index, ...]:
    indexes = []
    for row in conn.execute(f"PRAGMA index_list({_ident(table)})"):
        name = row["name"]
        column_rows = conn.execute(f"PRAGMA index_xinfo({_ident(name)})").fetchall()
        columns = tuple(r["name"] for r in column_rows if r["key"])
        definition_row = conn.execute(
            "SELECT sql FROM sqlite_schema WHERE type='index' AND name=?", (name,)
        ).fetchone()
        indexes.append(
            Index(
                name=name,
                unique=bool(row["unique"]),
                origin=row["origin"],
                partial=bool(row["partial"]),
                columns=columns,
                definition=definition_row["sql"] if definition_row else None,
                key_details=tuple(
                    (r["name"], r["coll"], bool(r["desc"])) for r in column_rows if r["key"]
                ),
            )
        )
    return tuple(sorted(indexes, key=lambda index: index.name))


def load_schema(filename: str | Path) -> Schema:
    """Read only schema metadata; never create or change a database file."""
    path = Path(filename).expanduser().resolve()
    if not path.is_file():
        raise SchemaReadError(f"Database file not found: {path}")
    for suffix in ("-wal", "-journal"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise SchemaReadError(f"Active journal/WAL detected: {sidecar}; use a stable backup")
    if sqlite3.sqlite_version_info < (3, 37):
        raise SchemaReadError("SQLite 3.37 or newer is required")
    conn = None
    try:
        # immutable=1 is safe for stable snapshots, not actively modified databases.
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        rows = conn.execute(
            "SELECT type,name,sql FROM sqlite_schema "
            "WHERE type IN ('table','view','trigger') AND name NOT GLOB 'sqlite_*' "
            "ORDER BY type,name"
        ).fetchall()
        flags = {r["name"]: r for r in conn.execute("PRAGMA table_list")}
        tables, views, triggers = [], [], []
        for row in rows:
            name = row["name"]
            if row["type"] == "view":
                views.append(View(name, row["sql"]))
                continue
            if row["type"] == "trigger":
                triggers.append(View(name, row["sql"]))
                continue
            if name in flags and flags[name]["type"] == "shadow":
                continue
            columns = tuple(
                Column(
                    name=c["name"],
                    declared_type=c["type"],
                    not_null=bool(c["notnull"]),
                    default=c["dflt_value"],
                    primary_key_position=c["pk"],
                    hidden=c["hidden"],
                )
                for c in conn.execute(f"PRAGMA table_xinfo({_ident(name)})")
            )
            info = flags.get(name)
            tables.append(
                Table(
                    name=name,
                    columns=columns,
                    foreign_keys=_foreign_keys(conn, name),
                    indexes=_indexes(conn, name),
                    definition=row["sql"],
                    strict=bool(info["strict"]) if info else False,
                    without_rowid=bool(info["wr"]) if info else False,
                )
            )
        return Schema(
            tuple(sorted(tables, key=lambda x: x.name)),
            tuple(sorted(views, key=lambda x: x.name)),
            tuple(sorted(triggers, key=lambda x: x.name)),
        )
    except (sqlite3.Error, OSError) as exc:
        raise SchemaReadError(f"Cannot inspect SQLite database {path}: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()
