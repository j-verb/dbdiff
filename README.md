# DBDiff

A read-only SQLite schema comparison tool with a keyboard-first Textual interface.

Version 0.1.0 development is underway. This repository contains a Python package, demo database builder, tests and GitHub Actions configuration.

## Quick start

```bash
git clone https://github.com/j-verb/dbdiff.git
cd dbdiff
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
dbdiff
```

Run `dbdiff before.db after.db` or `dbdiff before.db after.db --json` to compare databases.

DBDiff does not modify source databases. For SQLite files with ongoing writes, compare consistent database snapshots rather than live files.
