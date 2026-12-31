"""Immutable metadata and comparison models."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Column:
    name: str
    declared_type: str
    not_null: bool
    default: str | None
    primary_key_position: int
    hidden: int = 0


@dataclass(frozen=True)
class ForeignKey:
    id: int
    target_table: str
    from_columns: tuple[str, ...]
    to_columns: tuple[str | None, ...]
    on_update: str
    on_delete: str
    match: str


@dataclass(frozen=True)
class Index:
    name: str
    unique: bool
    origin: str
    partial: bool
    columns: tuple[str | None, ...]
    definition: str | None
    key_details: tuple[tuple[str | None, str | None, bool], ...] = ()


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[Column, ...]
    foreign_keys: tuple[ForeignKey, ...]
    indexes: tuple[Index, ...]
    definition: str | None
    strict: bool = False
    without_rowid: bool = False


@dataclass(frozen=True)
class View:
    name: str
    definition: str | None


@dataclass(frozen=True)
class Schema:
    tables: tuple[Table, ...]
    views: tuple[View, ...]
    triggers: tuple[View, ...] = ()


@dataclass(frozen=True)
class Change:
    status: Literal["added", "removed", "modified"]
    kind: str
    path: str
    before: str | None = None
    after: str | None = None


@dataclass(frozen=True)
class Comparison:
    source: str
    target: str
    changes: tuple[Change, ...]
    backend: str = "SQLite"

    @property
    def counts(self) -> dict[str, int]:
        return {
            status: sum(c.status == status for c in self.changes)
            for status in ("added", "removed", "modified")
        }
