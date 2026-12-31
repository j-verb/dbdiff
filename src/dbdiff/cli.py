"""Command-line entry point."""

import argparse
import sys

from . import __version__
from .compare import compare_schemas
from .reports import FORMATS, render_report, write_report
from .sqlite import SchemaReadError, load_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare two SQLite schemas (read only)")
    parser.add_argument("source", nargs="?")
    parser.add_argument("target", nargs="?")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--json", action="store_true", help="Output JSON")
    formats.add_argument("--format", choices=FORMATS, help="Output report instead of TUI")
    parser.add_argument("--output", help="Create a new report file (never overwrite)")
    parser.add_argument("--version", action="version", version=f"DBDiff {__version__}")
    args = parser.parse_args(argv)
    fmt = "json" if args.json else args.format
    if bool(args.source) != bool(args.target):
        parser.error("specify both databases, or neither for a demo")
    if args.output and not fmt:
        parser.error("--output requires --format or --json")
    if not args.source:
        from .demo import demo_databases

        with demo_databases() as (source, target):
            return _run(source, target, fmt, args.output, demo=True)
    return _run(args.source, args.target, fmt, args.output)


def _run(source: str, target: str, fmt: str | None, output: str | None, demo: bool = False) -> int:
    try:
        result = compare_schemas(
            load_schema(source),
            load_schema(target),
            "demo/before.db" if demo else source,
            "demo/after.db" if demo else target,
        )
        if fmt:
            if output:
                write_report(output, result, fmt)
            else:
                print(render_report(result, fmt), end="")
        else:
            from .tui import DBDiffApp

            DBDiffApp(result).run()
    except (SchemaReadError, OSError) as exc:
        print(f"dbdiff: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
