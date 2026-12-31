"""Command-line entry point."""
import argparse
import json
import sys
from dataclasses import asdict
from . import __version__
from .compare import compare_schemas
from .sqlite import SchemaReadError, load_schema

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare two SQLite schemas (read only)")
    parser.add_argument("source", nargs="?")
    parser.add_argument("target", nargs="?")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    parser.add_argument("--version", action="version", version=f"DBDiff {__version__}")
    args = parser.parse_args(argv)
    if bool(args.source) != bool(args.target):
        parser.error("specify both databases, or neither for a demo")
    if not args.source:
        if args.json:
            parser.error("--json requires source and target")
        from .demo import demo_databases
        with demo_databases() as (source, target):
            return _run(source, target, False)
    return _run(args.source, args.target, args.json)

def _run(source: str, target: str, json_output: bool) -> int:
    try:
        result = compare_schemas(load_schema(source), load_schema(target), source, target)
    except SchemaReadError as exc:
        print(f"dbdiff: {exc}", file=sys.stderr)
        return 2
    if json_output:
        print(json.dumps(asdict(result), indent=2))
    else:
        from .tui import DBDiffApp
        DBDiffApp(result).run()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
