# DBDiff v0.3.0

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
`git switch feat/sqlite-v0.3` before installing.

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
- **Contributors**: per-person/snapshot counts, share bars, findings, and possible overlaps.
- **Migration**: comment-only candidate DDL and manual review notes.
- **Export**: choose JSON, Markdown, text or migration; enter a new filename and press Enter.

The results list and source/target panels display details for the selected change.
Use arrows or j/k in results; Tab cycles focus; [ and ] cycle tabs outside text
inputs; / focuses search; e opens Export; c opens Contributors; Escape returns focus to results/tabs;
q quits outside text inputs. Status filtering and case-insensitive search
apply across the comparison tabs.

## Contributor comparison (v0.3)

Run the built-in team demonstration:

```bash
dbdiff --team-demo
```

Compare independent snapshots made from the **same baseline**. Each developer
works on a separate, consistent SQLite copy; use a proper backup of an active
database instead of copying it while it is being written.

```bash
dbdiff baseline.db --contributor 'Alice=alice.db' --contributor 'Bob=bob.db'
```

The Contributors tab opens automatically. Each row shows additions, modifications,
removals, total findings, percentage and a bar. Select a row with arrows or j/k,
press Enter to move to its findings, and use / or the status selector to filter
the selected group. The lower panel displays before/after details and overlap
warnings. Bars always represent the full unfiltered group totals.

If you also have a merged/target snapshot, compare it against the baseline and
match its findings to the developer snapshots:

```bash
dbdiff baseline.db merged.db --contributor 'Alice=alice.db' --contributor 'Bob=bob.db'
dbdiff baseline.db merged.db --contributor 'Alice=alice.db' --contributor 'Bob=bob.db' --format markdown --output team.md
dbdiff --team-demo --json
```

- **Independent mode:** each named snapshot's findings are counted independently.
  Identical findings present in two snapshots count once per snapshot. The normal
  comparison tabs show the first named snapshot; Contributors and Export cover all.
- **Target matching mode:** every baseline-to-target finding counts once. Exact
  matches in only one supplied snapshot are labeled `Match: Name`;
  exact matches in multiple snapshots are `Shared matches`; unmatched findings are
  `Unknown`. An integrated change can match neither snapshot (for example,
  combined CREATE TABLE SQL), even if individual column changes match.
  Names are user-supplied labels, not verified identities.
- **Overlap review:** the same reported object kind/path appearing in multiple
  snapshots is labeled identical or divergent. This is a conservative review
  signal, not semantic conflict detection or an automatic merge. Dotted
  identifiers and SQL formatting can cause ambiguous or extra findings.
- **Exports:** JSON, Markdown and plain text include full group statistics,
  matching candidate names, overlap warnings and independent comparisons.
  Migration preview is available in team mode only when an explicit target is
  supplied and refers to that target alone.

**Important:** SQLite files have no authenticated schema authorship metadata.
Exact matches are similarity evidence, not proof that a particular person
performed a change; snapshots must actually share the declared baseline.
These are snapshot differences, not a timestamped activity history. Git
migration authorship and database auditing are planned future features.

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
non-executable migration preview, and headless Textual interaction tests, contributor grouping, overlap detection, and team report export.
CI tests Python 3.10, 3.12 and 3.13.

## Roadmap

- PostgreSQL support.
- More detailed migration suggestions with dependency analysis and validation.
- Normalization-aware comparisons and integration with SchemaLens.

MIT licensed.
