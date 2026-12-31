"""Deterministic comparison of SQLite schema metadata."""

import json
import re
from collections import Counter
from dataclasses import asdict

from .model import Change, Column, Comparison, Index, Schema, Table, View

# A small SQL lexer: quotes and comments remain atomic, so CHECK inside a
# string, quoted identifier or comment cannot be mistaken for a constraint.
_TOKEN = re.compile(
    r"""--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|"""
    r"""`(?:``|[^`])*`|\[[^\]]*\]|[A-Za-z_][\w$]*|\s+|.""",
    re.DOTALL,
)


def check_expressions(sql: str | None) -> Counter[str]:
    tokens = [
        t for t in _TOKEN.findall(sql or "") if not t.isspace() and not t.startswith(("--", "/*"))
    ]
    checks: Counter[str] = Counter()
    for i, token in enumerate(tokens[:-1]):
        if token.upper() != "CHECK" or tokens[i + 1] != "(":
            continue
        depth = 0
        for end in range(i + 1, len(tokens)):
            depth += (tokens[end] == "(") - (tokens[end] == ")")
            if depth == 0:
                checks[" ".join(tokens[i + 2 : end])] += 1
                break
    return checks


def _display(item: Table | Column | Index | View) -> str:
    if isinstance(item, (Table, Index, View)) and item.definition:
        return item.definition
    return json.dumps(asdict(item), indent=2, ensure_ascii=False)


def _foreign_keys(table: Table) -> Counter[str]:
    return Counter(
        json.dumps(
            {
                "references": fk.target_table,
                "from": fk.from_columns,
                "to": fk.to_columns,
                "on_update": fk.on_update,
                "on_delete": fk.on_delete,
                "match": fk.match,
            },
            ensure_ascii=False,
        )
        for fk in table.foreign_keys
    )


def _unique_keys(table: Table) -> Counter[str]:
    return Counter(
        json.dumps(i.key_details, ensure_ascii=False) for i in table.indexes if i.origin == "u"
    )


def compare_schemas(
    source: Schema, target: Schema, source_name: str = "source", target_name: str = "target"
) -> Comparison:
    changes: list[Change] = []

    def named(kind: str, prefix: str, old_items: tuple, new_items: tuple) -> None:
        old = {obj.name: obj for obj in old_items}
        new = {obj.name: obj for obj in new_items}
        for name in sorted(old.keys() | new.keys()):
            path = f"{prefix}{name}"
            if name not in old:
                changes.append(Change("added", kind, path, after=_display(new[name])))
            elif name not in new:
                changes.append(Change("removed", kind, path, before=_display(old[name])))
            elif old[name] != new[name] and kind != "table":
                changes.append(
                    Change("modified", kind, path, _display(old[name]), _display(new[name]))
                )

    def constraints(kind: str, name: str, old: Counter, new: Counter) -> None:
        for signature, count in sorted((old - new).items()):
            changes.extend(Change("removed", kind, name, before=signature) for _ in range(count))
        for signature, count in sorted((new - old).items()):
            changes.extend(Change("added", kind, name, after=signature) for _ in range(count))

    named("table", "", source.tables, target.tables)
    named("view", "", source.views, target.views)
    named("trigger", "", source.triggers, target.triggers)
    old_tables = {t.name: t for t in source.tables}
    new_tables = {t.name: t for t in target.tables}
    for name in sorted(old_tables.keys() | new_tables.keys()):
        old = old_tables.get(name)
        new = new_tables.get(name)
        # Explicit indexes on added/removed tables are independent schema objects.
        named(
            "index",
            f"{name}.",
            tuple(i for i in old.indexes if i.origin == "c") if old else (),
            tuple(i for i in new.indexes if i.origin == "c") if new else (),
        )
        if old is None or new is None:
            continue
        named("column", f"{name}.", old.columns, new.columns)
        constraints("foreign key", name, _foreign_keys(old), _foreign_keys(new))
        constraints("unique", name, _unique_keys(old), _unique_keys(new))
        constraints(
            "check", name, check_expressions(old.definition), check_expressions(new.definition)
        )

        def pk(t: Table) -> tuple[str, ...]:
            return tuple(
                c.name
                for c in sorted(t.columns, key=lambda c: c.primary_key_position)
                if c.primary_key_position
            )

        old_pk, new_pk = pk(old), pk(new)
        if old_pk != new_pk:
            changes.append(Change("modified", "primary key", name, str(old_pk), str(new_pk)))
        old_flags = (old.strict, old.without_rowid)
        new_flags = (new.strict, new.without_rowid)
        if old_flags != new_flags:
            changes.append(
                Change("modified", "table options", name, str(old_flags), str(new_flags))
            )
        old_order = tuple(c.name for c in old.columns)
        new_order = tuple(c.name for c in new.columns)
        if old_order != new_order and set(old_order) == set(new_order):
            changes.append(Change("modified", "column order", name, str(old_order), str(new_order)))
        # Always expose DDL changes: a simultaneous column change must not
        # hide a changed CHECK, collation, generated expression, or FK deferral.
        if old.definition != new.definition:
            changes.append(Change("modified", "table SQL", name, old.definition, new.definition))
    changes.sort(key=lambda c: (c.path, c.kind, c.status, c.before or "", c.after or ""))
    return Comparison(source_name, target_name, tuple(changes))
