"""Pure filtering, comparison reports and comment-only migration previews."""

import json
from dataclasses import asdict
from pathlib import Path

from .model import Change, Comparison

CATEGORIES = {
    "overview": None,
    "tables": {"schema", "table", "table options", "view", "trigger", "sequence", "enum"},
    "columns": {"column", "column order"},
    "indexes": {"index"},
    "constraints": {
        "foreign key",
        "unique",
        "check",
        "primary key",
        "exclusion",
        "not null",
        "constraint",
    },
    "sql": {"table SQL", "table", "view", "trigger", "index"},
}
FORMATS = ("json", "markdown", "text", "migration")


def filtered_changes(
    result: Comparison, category: str = "overview", status: str = "all", search: str = ""
) -> tuple[Change, ...]:
    kinds = CATEGORIES[category]
    if result.backend == "PostgreSQL" and category == "sql":
        kinds = None  # unified catalog-definition diff for all PG object kinds
    query = search.casefold().strip()
    return tuple(
        c
        for c in result.changes
        if (kinds is None or c.kind in kinds)
        and (status == "all" or c.status == status)
        and query in " ".join((c.path, c.kind, c.before or "", c.after or "")).casefold()
    )


def migration_preview(result: Comparison) -> str:
    """This is deliberately NOT an executable migration or dependency plan."""
    lines = [
        f"-- DBDiff {result.backend} REVIEW ONLY: source -> target",
        "-- All lines are comments. No migration is executed or validated.",
        "-- Verify dependencies, data preservation, backups and business rules.",
        "-- Changed/removed objects require manual planning; no DROP is generated.",
        "--",
    ]
    for c in result.changes:
        # JSON escaping keeps identifiers with embedded newlines on a single comment line.
        lines.append(f"-- {c.status.upper()} {c.kind}: {json.dumps(c.path)}")
        if result.backend == "PostgreSQL":
            lines.append("-- Manual review required; catalog metadata, not executable DDL.")
            for tag, value in (("SOURCE", c.before), ("TARGET", c.after)):
                if value:
                    lines.append("-- " + tag)
                    lines.extend("-- " + line for line in value.splitlines())
        elif c.status == "added" and c.kind in {"table", "index", "view", "trigger"} and c.after:
            lines.append("-- Candidate target DDL (inspect dependencies and side effects):")
            lines.extend("-- " + line for line in c.after.splitlines())
        else:
            lines.append("-- Manual review required; inspect source/target definitions.")
        lines.append("--")
    if not result.changes:
        lines.append("-- No differences detected.")
    return "\n".join(lines) + "\n"


def render_report(result: Comparison, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(asdict(result), indent=2, ensure_ascii=False) + "\n"
    if fmt == "migration":
        return migration_preview(result)
    if fmt not in {"text", "markdown"}:
        raise ValueError(f"Unsupported report format: {fmt}")
    # Indented Markdown code blocks safely display arbitrary catalog text.
    counts = result.counts
    header = [
        f"DBDiff - {result.backend} schema comparison",
        f"Source: {result.source}",
        f"Target: {result.target}",
        " · ".join(f"{v} {k}" for k, v in counts.items()),
    ]
    lines = [("# " if fmt == "markdown" else "") + header[0]]
    for item in header[1:]:
        lines.extend(["", *("    " + line for line in item.splitlines())])
    for c in result.changes:
        summary = f"{c.status.upper()} {c.kind}: {c.path}"
        lines.extend(["", *("    " + line for line in summary.splitlines())])
        for label, value in (("SOURCE", c.before), ("TARGET", c.after)):
            lines.extend(
                ["", f"    {label}", *("    " + line for line in (value or "—").splitlines())]
            )
    return "\n".join(lines) + "\n"


def write_report(path: str, result: Comparison, fmt: str) -> None:
    """Never overwrite an existing file (including an input database)."""
    with Path(path).expanduser().open("x", encoding="utf-8") as handle:
        handle.write(render_report(result, fmt))
