# DBDiff

A keyboard-first, read-only SQLite schema comparison app built with Python and Textual, using a Codelex-inspired terminal theme.

## Features

- Compare SQLite tables, views, columns, foreign keys and explicitly created indexes.
- Review column types, defaults, nullability and primary key order.
- Identify added, removed and modified schema objects.
- Inspect changes in the interactive terminal UI or export machine-readable JSON.
- Run a built-in demonstration without supplying database files.
- Read-only mode: application rows are never queried.

## Setup (Ubuntu)

Requires Python 3.10+ and SQLite 3.37+.

```bash
git clone https://github.com/j-verb/dbdiff.git
cd dbdiff
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Usage

```bash
dbdiff                             # sample databases + terminal interface
dbdiff before.db after.db          # compare two SQLite files
dbdiff before.db after.db --json   # print machine-readable changes
dbdiff before.db after.db --json > differences.json
pytest -q
ruff check .
```

Navigation: arrow keys, `j` / `k` to move; `q` to quit; `e` for JSON-export instructions.

## Safety and limitations

This version is **metadata only**. It never executes database migrations, modifies input databases or reads application rows. Source → target comparison reports objects added to the target as additions.

SQLite connections use `mode=ro&immutable=1`, so compare **stable database snapshots** rather than live, actively modified SQLite databases. `immutable=1` skips journaling and WAL coordination.

Object renames appear as additions and removals. Autoindexes aren't compared as named indexes. Triggers and virtual tables are not comprehensively handled. A change in raw CREATE TABLE SQL may be shown as a broad table SQL change; whitespace-only formatting differences can appear. This is a useful baseline comparison, not a formal migration planner.

## Next releases

v0.2: triggers, richer constraints, and structured report export.
v0.3: PostgreSQL metadata inspection.
v0.4: proposed migration SQL, always review-only.
Future: optional normalization analysis and SchemaLens integration.

MIT licensed.
