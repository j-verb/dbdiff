"""Deterministic comparison of SQLite schema metadata."""
from dataclasses import asdict
from .model import Change, Comparison, Schema

def _repr(obj: object) -> str:
    return str(asdict(obj))

def compare_schemas(source: Schema, target: Schema,
                    source_name: str = "source", target_name: str = "target") -> Comparison:
    changes: list[Change] = []
    def compare_named(kind: str, prefix: str, old_items: tuple, new_items: tuple) -> None:
        old = {obj.name: obj for obj in old_items}
        new = {obj.name: obj for obj in new_items}
        for name in sorted(old.keys() | new.keys()):
            path = f"{prefix}{name}"
            if name not in old:
                changes.append(Change("added", kind, path, after=_repr(new[name])))
            elif name not in new:
                changes.append(Change("removed", kind, path, before=_repr(old[name])))
            elif old[name] != new[name] and kind != "table":
                changes.append(Change("modified", kind, path, _repr(old[name]), _repr(new[name])))
    compare_named("table", "", source.tables, target.tables)
    compare_named("view", "", source.views, target.views)
    old_tables = {t.name: t for t in source.tables}
    new_tables = {t.name: t for t in target.tables}
    for name in sorted(old_tables.keys() & new_tables.keys()):
        old, new = old_tables[name], new_tables[name]
        compare_named("column", f"{name}.", old.columns, new.columns)
        compare_named("index", f"{name}.",
                      tuple(i for i in old.indexes if i.origin == "c"),
                      tuple(i for i in new.indexes if i.origin == "c"))
        def fk_keys(table: object) -> set:
            return {(fk.target_table, fk.from_columns, fk.to_columns,
                     fk.on_update, fk.on_delete, fk.match) for fk in table.foreign_keys}
        old_fk, new_fk = fk_keys(old), fk_keys(new)
        for fk in sorted(old_fk - new_fk):
            changes.append(Change("removed", "foreign key", name, before=str(fk)))
        for fk in sorted(new_fk - old_fk):
            changes.append(Change("added", "foreign key", name, after=str(fk)))
        old_flags = (old.strict, old.without_rowid)
        new_flags = (new.strict, new.without_rowid)
        if old_flags != new_flags:
            changes.append(Change("modified", "table options", name,
                                  str(old_flags), str(new_flags)))
        if old.definition != new.definition and not any(
            c.path.startswith(f"{name}.") or
            (c.path == name and c.kind in ("foreign key", "table options"))
            for c in changes
        ):
            changes.append(Change("modified", "table SQL", name, old.definition, new.definition))
    changes.sort(key=lambda c: (c.path, c.kind, c.status))
    return Comparison(source_name, target_name, tuple(changes))
