# DBDiff v0.2.0

A keyboard-first SQLite schema comparison tool built with Python and Textual.
Designed for Linux and tmux, with a clean Codelex-inspired dark theme.

## Install

Requires Python 3.10+ and SQLite 3.37+.

```bash
git clone https://github.com/j-verb/dbdiff.git
cd dbdiff
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
dbdiff --version
dbdiff
```

If testing the development branch before merging, run
`git switch feat/sqlite-v0.2` before installing.

## Use

```bash
dbdiff                          # built-in demo
dbdiff before.db after.db       # interactive schema comparison
dbdiff before.db after.db --json
dbdiff before.db after.db --format markdown --output changes.md
dbdiff before.db after.db --format text
dbdiff before.db after.db --format migration --output review.sql
dbdiff --format json            # demo report
```

Source → target: added means only in target; removed means only in source.
Reports contain the full comparison, even when the interactive display is filtered.
`--output` creates a new file and refuses to overwrite existing files.
Without it, reports go to stdout; shell redirection can overwrite files, so use caution.

## Interface

- **Overview**: all changes with color-coded status.
- **Tables**: tables, views, triggers and table options.
- **Columns**: changes to columns and ordering.
- **Indexes**: explicitly created indexes, including unique/partial/expression indexes.
- **Constraints**: primary keys, foreign keys, UNIQUE constraints and CHECK expressions.
- **SQL Diff**: unified diff for table, view, trigger and index definitions.
- **Migration**: comment-only candidate DDL and manual review notes.
- **Export**: choose JSON, Markdown, text or migration; enter a new filename and press Enter.

The results list and source/target panels display details for the selected change.
Use arrows or j/k in results; Tab cycles focus; [ and ] cycle tabs outside text
inputs; / focuses search; e opens Export; Escape returns focus to results/tabs;
q quits outside text inputs. Status filtering and case-insensitive search
apply across the comparison tabs.

## Safety and scope

- Metadata only: no application rows are read, no migrations are executed,
  no schema is modified, and no normalization is performed.
- Compare stable, consistent SQLite snapshots. Read-only immutable connections
  deliberately skip WAL/journal coordination; nonempty WAL/journal sidecars are
  rejected, but this cannot guarantee that a file will remain stable. Use a
  proper SQLite backup of a live database rather than copying a live file.
- The migration preview is a **comment-only review document**, not a runnable
  migration, dependency-ordered plan or guarantee of data preservation.
  It shows candidate target DDL for added objects and flags other changes
  for manual review. No DROP commands are generated.
- Raw table DDL changes are reported even when structured changes also exist.
  Counts represent individual findings, not distinct objects; formatting-only
  changes can appear. Renames are represented as additions/removals.
- CHECK comparison uses token matching, not a full SQL parser or semantic proof.
  Constraints on added/removed tables are represented by the table definition.
  UNIQUE constraints use SQLite-generated index signatures; deferral, collations
  and other unmodeled details are visible through raw DDL changes.
- Virtual tables and extension-defined modules are not comprehensively supported.
  SQLite shadow tables are excluded. PostgreSQL is not yet supported.

## Development

```bash
python -m pip install -e '.[dev]'
python -m ruff check .
python -m pytest -q
```

Tests cover metadata, constraint differences, safe export, WAL rejection, the
non-executable migration preview, and a headless Textual interaction test.
CI tests Python 3.10, 3.12 and 3.13.

## Roadmap

- PostgreSQL support.
- More detailed migration suggestions with dependency analysis and validation.
- Normalization-aware comparisons and integration with SchemaLens.

MIT licensed.
