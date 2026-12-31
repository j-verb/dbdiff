"""Command-line entry point."""

import argparse
import sys

from . import __version__
from .compare import compare_schemas
from .contributors import build_team, parse_spec, render_team, write_team
from .reports import FORMATS, render_report, write_report
from .sqlite import SchemaReadError, load_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare SQLite or PostgreSQL schemas (read only)")
    parser.add_argument("source", nargs="?")
    parser.add_argument("target", nargs="?")
    parser.add_argument(
        "--postgres",
        action="store_true",
        help="PostgreSQL mode: source/target are DSN environment variable names",
    )
    parser.add_argument(
        "--schema",
        action="append",
        default=[],
        help="PostgreSQL schema to inspect (repeat; default public)",
    )
    parser.add_argument(
        "--contributor",
        action="append",
        default=[],
        metavar="NAME=SNAPSHOT",
        help="Independent snapshot against source baseline (repeat)",
    )
    parser.add_argument("--team-demo", action="store_true", help="Show contributor demo")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--json", action="store_true", help="Output JSON")
    formats.add_argument("--format", choices=FORMATS, help="Output report instead of TUI")
    parser.add_argument("--output", help="Create a new report file (never overwrite)")
    parser.add_argument("--version", action="version", version=f"DBDiff {__version__}")
    args = parser.parse_args(argv)
    fmt = "json" if args.json else args.format
    if not args.contributor and not args.team_demo and bool(args.source) != bool(args.target):
        parser.error("specify both databases, or neither for a demo")
    if args.output and not fmt:
        parser.error("--output requires --format or --json")
    if args.schema and not args.postgres:
        parser.error("--schema requires --postgres")
    if args.postgres:
        if args.team_demo or not args.source:
            parser.error("--postgres requires a source environment variable; no live demo")
        from .postgres import valid_ref, validate_schemas

        try:
            schemas = validate_schemas(tuple(args.schema or ["public"]))
            named = [parse_spec(spec) for spec in args.contributor]
            refs = [args.source, *(ref for _, ref in named)]
            if args.target:
                refs.append(args.target)
            if not all(valid_ref(ref) for ref in refs):
                raise ValueError("In PostgreSQL mode supply environment variable names, not DSNs")
        except ValueError as exc:
            parser.error(str(exc))
        if not args.target and not named:
            parser.error("--postgres requires a target or contributor snapshots")
        return _run_pg(args.source, args.target, named, schemas, fmt, args.output)
    if args.team_demo:
        if args.source or args.target or args.contributor:
            parser.error("--team-demo cannot be combined with database arguments")
        from .demo import demo_team

        with demo_team() as (baseline, named, target):
            return _run_team(baseline, named, target, fmt, args.output)
    if args.contributor:
        if not args.source:
            parser.error("--contributor requires a common baseline database")
        try:
            named = [parse_spec(spec) for spec in args.contributor]
        except ValueError as exc:
            parser.error(str(exc))
        return _run_team(args.source, named, args.target, fmt, args.output)
    if not args.source:
        from .demo import demo_databases

        with demo_databases() as (source, target):
            return _run(source, target, fmt, args.output, demo=True)
    return _run(args.source, args.target, fmt, args.output)


def _run_pg(
    source: str,
    target: str | None,
    named: list[tuple[str, str]],
    schemas: tuple[str, ...],
    fmt: str | None,
    output: str | None,
) -> int:
    from .postgres import build_pg_team, compare_pg, load_pg_snapshot

    try:
        if named:
            team = build_pg_team(source, named, target, schemas)
            if fmt:
                if output:
                    write_team(output, team, fmt)
                else:
                    print(render_team(team, fmt), end="")
            else:
                from .tui import DBDiffApp

                comparison = (
                    team.target if team.target is not None else team.snapshots[0].comparison
                )
                DBDiffApp(comparison, team=team).run()
        else:
            assert target is not None
            before, after = load_pg_snapshot(source, schemas), load_pg_snapshot(target, schemas)
            if not before.objects and not after.objects:
                raise SchemaReadError("No selected PostgreSQL schemas found in either database")
            result = compare_pg(before, after, source, target)
            if fmt:
                if output:
                    write_report(output, result, fmt)
                else:
                    print(render_report(result, fmt), end="")
            else:
                from .tui import DBDiffApp

                DBDiffApp(result).run()
    except (SchemaReadError, OSError, ValueError) as exc:
        print(f"dbdiff: {exc}", file=sys.stderr)
        return 2
    return 0


def _run_team(
    baseline: str,
    named: list[tuple[str, str]],
    target: str | None,
    fmt: str | None,
    output: str | None,
) -> int:
    try:
        team = build_team(baseline, named, target)
        if fmt:
            if output:
                write_team(output, team, fmt)
            else:
                print(render_team(team, fmt), end="")
        else:
            from .tui import DBDiffApp

            primary = team.target if team.target is not None else team.snapshots[0].comparison
            DBDiffApp(primary, team=team).run()
    except (SchemaReadError, OSError, ValueError) as exc:
        print(f"dbdiff: {exc}", file=sys.stderr)
        return 2
    return 0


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
