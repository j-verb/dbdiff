"""Read-only PostgreSQL catalog snapshots, independent of the SQLite model."""

import json
import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .model import Change, Comparison
from .sqlite import SchemaReadError

if TYPE_CHECKING:
    from .contributors import TeamReport

# Static SQL; only a bound array of schema names is passed by the caller.
# No queries select application-table rows, sequence values, or data statistics.
QUERIES = (
    (
        "schema",
        """
        SELECT n.nspname AS schema_name
        FROM pg_catalog.pg_namespace n
        WHERE n.nspname::text = ANY(%s::text[])
    """,
    ),
    (
        "table",
        """
        SELECT n.nspname AS schema_name, c.relname AS object_name,
               c.relkind AS relation_kind, c.relpersistence AS persistence,
               CASE WHEN c.relkind = 'p' THEN pg_catalog.pg_get_partkeydef(c.oid)
                    ELSE NULL END AS partition_key,
               pg_catalog.pg_get_expr(c.relpartbound, c.oid) AS partition_bound,
               ARRAY(SELECT pg_catalog.quote_ident(pn.nspname) || '.' ||
                            pg_catalog.quote_ident(pc.relname)
                     FROM pg_catalog.pg_inherits h
                     JOIN pg_catalog.pg_class pc ON pc.oid = h.inhparent
                     JOIN pg_catalog.pg_namespace pn ON pn.oid = pc.relnamespace
                     WHERE h.inhrelid = c.oid ORDER BY h.inhseqno) AS parents
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('r', 'p')
    """,
    ),
    (
        "column",
        """
        SELECT n.nspname AS schema_name, c.relname AS relation_name,
               a.attname AS object_name,
               row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum) AS position,
               pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
               a.attnotnull AS not_null, a.attidentity AS identity,
               a.attgenerated AS generated,
               pg_catalog.pg_get_expr(d.adbin, d.adrelid) AS default_or_expression,
               CASE WHEN co.oid IS NOT NULL THEN
                    pg_catalog.quote_ident(cn.nspname) || '.' ||
                    pg_catalog.quote_ident(co.collname) END AS collation
        FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        LEFT JOIN pg_catalog.pg_collation co ON co.oid = a.attcollation
        LEFT JOIN pg_catalog.pg_namespace cn ON cn.oid = co.collnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('r','p','v','m')
              AND a.attnum > 0 AND NOT a.attisdropped
    """,
    ),
    (
        "constraint",
        """
        SELECT n.nspname AS schema_name, c.relname AS relation_name,
               k.conname AS object_name, k.contype AS constraint_type,
               pg_catalog.pg_get_constraintdef(k.oid, false) AS definition,
               k.convalidated AS validated, k.condeferrable AS deferrable,
               k.condeferred AS initially_deferred
        FROM pg_catalog.pg_constraint k
        JOIN pg_catalog.pg_class c ON c.oid = k.conrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('r','p')
          AND k.contype IN ('p','u','f','c','x','n')
    """,
    ),
    (
        "index",
        """
        SELECT n.nspname AS schema_name, c.relname AS relation_name,
               ic.relname AS object_name,
               pg_catalog.pg_get_indexdef(i.indexrelid) AS definition,
               i.indisunique AS is_unique, i.indisprimary AS is_primary,
               i.indisvalid AS is_valid, i.indisready AS is_ready
        FROM pg_catalog.pg_index i
        JOIN pg_catalog.pg_class c ON c.oid = i.indrelid
        JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('r','p','m')
    """,
    ),
    (
        "view",
        """
        SELECT n.nspname AS schema_name, c.relname AS object_name,
               c.relkind AS relation_kind,
               pg_catalog.pg_get_viewdef(c.oid, false) AS definition,
               c.reloptions AS options
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('v','m')
    """,
    ),
    (
        "trigger",
        """
        SELECT n.nspname AS schema_name, c.relname AS relation_name,
               t.tgname AS object_name,
               pg_catalog.pg_get_triggerdef(t.oid, false) AS definition,
               t.tgenabled AS enabled
        FROM pg_catalog.pg_trigger t
        JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND c.relkind IN ('r','p','v','m')
              AND NOT t.tgisinternal
    """,
    ),
    (
        "sequence",
        """
        SELECT n.nspname AS schema_name, c.relname AS object_name,
               pg_catalog.format_type(s.seqtypid, NULL) AS data_type,
               s.seqstart AS start_value, s.seqincrement AS increment,
               s.seqmin AS minimum, s.seqmax AS maximum, s.seqcache AS cache,
               s.seqcycle AS cycle
        FROM pg_catalog.pg_sequence s
        JOIN pg_catalog.pg_class c ON c.oid = s.seqrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname::text = ANY(%s::text[])
    """,
    ),
    (
        "enum",
        """
        SELECT n.nspname AS schema_name, t.typname AS object_name,
               ARRAY(SELECT e.enumlabel::text FROM pg_catalog.pg_enum e
                     WHERE e.enumtypid = t.oid ORDER BY e.enumsortorder) AS labels
        FROM pg_catalog.pg_type t
        JOIN pg_catalog.pg_namespace n ON n.oid = t.typnamespace
        WHERE n.nspname::text = ANY(%s::text[]) AND t.typtype = 'e'
    """,
    ),
)

CONSTRAINT_TYPES = {
    "p": "primary key",
    "u": "unique",
    "f": "foreign key",
    "c": "check",
    "x": "exclusion",
    "n": "not null",
}


@dataclass(frozen=True)
class PgObject:
    kind: str
    # Separate identity components prevent collisions with dots in identifiers.
    identity: tuple[str, ...]
    detail: str

    @property
    def path(self) -> str:
        return ".".join(_identifier(piece) for piece in self.identity)


@dataclass(frozen=True)
class PgSnapshot:
    objects: tuple[PgObject, ...]


def _identifier(value: str) -> str:
    if re.fullmatch(r"[a-z_][a-z0-9_$]*", value):
        return value
    return '"' + value.replace('"', '""') + '"'


def catalog_object(kind: str, row: dict) -> PgObject:
    data = dict(row)
    identity = tuple(
        data.pop(key) for key in ("schema_name", "relation_name", "object_name") if key in data
    )
    if kind == "constraint":
        kind = CONSTRAINT_TYPES.get(data["constraint_type"], "constraint")
    if kind == "view" and data.get("options"):
        data["options"] = sorted(data["options"])
    return PgObject(kind, identity, json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False))


def validate_schemas(schemas: tuple[str, ...]) -> tuple[str, ...]:
    if not schemas or any(
        not s or s.startswith("pg_") or s == "information_schema" for s in schemas
    ):
        raise ValueError("Specify one or more non-system PostgreSQL schemas")
    return tuple(dict.fromkeys(schemas))


def valid_ref(ref: str) -> bool:
    return re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", ref) is not None


def load_pg_snapshot(ref: str, schemas: tuple[str, ...] = ("public",)) -> PgSnapshot:
    """Resolve a connection string from an environment variable; never expose its value."""
    if not valid_ref(ref):
        raise SchemaReadError("PostgreSQL connections must be environment variable names, not DSNs")
    dsn = os.environ.get(ref)
    if not dsn or not dsn.strip():
        raise SchemaReadError(f"PostgreSQL connection environment variable {ref} is not set")
    schemas = validate_schemas(schemas)
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError:
        raise SchemaReadError(
            "Install PostgreSQL support: pip install 'dbdiff[postgres]'"
        ) from None

    try:
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as conn:
            if conn.info.server_version < 140000:
                raise SchemaReadError("DBDiff requires PostgreSQL 14 or newer")
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            # Transaction-local settings; never change server or database configuration.
            conn.execute("SET LOCAL search_path TO pg_catalog")
            conn.execute("SET LOCAL statement_timeout TO '15s'")
            conn.execute("SET LOCAL lock_timeout TO '5s'")
            objects = tuple(
                catalog_object(kind, row)
                for kind, query in QUERIES
                for row in conn.execute(query, (list(schemas),))
            )
            conn.rollback()
            return PgSnapshot(tuple(sorted(objects, key=lambda o: (o.kind, o.identity))))
    except (psycopg.Error, ValueError, OSError) as exc:
        # Driver errors can include connection parameters. Only report a safe code.
        code = getattr(exc, "sqlstate", None)
        detail = f" (SQLSTATE {code})" if code else ""
        raise SchemaReadError(
            f"PostgreSQL inspection failed for {ref}{detail}; check connection, access and schema"
        ) from None


def compare_pg(
    source: PgSnapshot, target: PgSnapshot, source_name: str = "source", target_name: str = "target"
) -> Comparison:
    before = {(o.kind, o.identity): o for o in source.objects}
    after = {(o.kind, o.identity): o for o in target.objects}
    changes = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old is None and new is not None:
            changes.append(Change("added", new.kind, new.path, after=new.detail))
        elif new is None and old is not None:
            changes.append(Change("removed", old.kind, old.path, before=old.detail))
        elif old is not None and new is not None and old.detail != new.detail:
            changes.append(Change("modified", old.kind, old.path, old.detail, new.detail))
    changes.sort(key=lambda c: (c.path, c.kind, c.status))
    return Comparison(source_name, target_name, tuple(changes), backend="PostgreSQL")


def build_pg_team(
    baseline: str, named_refs: list[tuple[str, str]], target: str | None, schemas: tuple[str, ...]
) -> "TeamReport":
    """Compare separately supplied PostgreSQL catalog snapshots against a baseline."""
    from .contributors import Snapshot, compare_team

    if len(named_refs) < 2:
        raise ValueError("Supply at least two named contributor snapshots")
    names = [name.casefold() for name, _ in named_refs]
    if len(set(names)) != len(names):
        raise ValueError("Contributor names must be unique (case-insensitive)")
    refs = [baseline, *(ref for _, ref in named_refs)]
    if len(set(refs)) != len(refs):
        raise ValueError("Baseline and contributor connection references must be distinct")
    base = load_pg_snapshot(baseline, schemas)
    peers = [(name, ref, load_pg_snapshot(ref, schemas)) for name, ref in named_refs]
    target_snapshot = load_pg_snapshot(target, schemas) if target is not None else None
    if not any(s.objects for s in (base, *(p[2] for p in peers))) and (
        target_snapshot is None or not target_snapshot.objects
    ):
        raise SchemaReadError("No selected PostgreSQL schemas found in any supplied database")
    snapshots = tuple(
        Snapshot(name, compare_pg(base, snapshot, baseline, ref)) for name, ref, snapshot in peers
    )
    merged = (
        compare_pg(base, target_snapshot, baseline, target)
        if target_snapshot is not None and target is not None
        else None
    )
    return compare_team(baseline, snapshots, merged)
