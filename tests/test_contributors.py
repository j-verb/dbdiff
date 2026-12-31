"""Common-baseline contributor matching, overlap reports, exports and TUI."""

import asyncio
import json
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input, Tabs

from dbdiff.cli import main
from dbdiff.contributors import build_team, parse_spec, render_team, write_team
from dbdiff.demo import demo_team
from dbdiff.tui import DBDiffApp


def test_independent_snapshot_counts() -> None:
    with demo_team() as (baseline, named, _):
        result = build_team(baseline, named)
        assert result.mode == "independent_snapshots"
        assert [g.name for g in result.groups] == ["Alice", "Bob"]
        assert result.total == sum(len(s.comparison.changes) for s in result.snapshots)
        assert sum(result.share(g) for g in result.groups) == pytest.approx(100)
        assert {(o.kind, o.classification) for o in result.overlaps} == {
            ("index", "same findings"),
            ("table SQL", "divergent; review"),
        }


def test_merged_attribution_is_partition_not_authorship() -> None:
    with demo_team() as (baseline, named, target):
        result = build_team(baseline, named, target)
        assert result.target is not None
        assert result.mode == "target_matches"
        assert result.total == len(result.target.changes)
        assert [len(g.findings) for g in result.groups] == [2, 2, 1, 2]
        shared = result.groups[2].findings[0]
        assert shared.candidates == ("Alice", "Bob")
        assert shared.change.kind == "index"
        assert {f.change.path for f in result.groups[3].findings} == {"audit", "customers"}
        assert sum(result.share(g) for g in result.groups) == pytest.approx(100)
        assert sorted((f.change for g in result.groups for f in g.findings), key=repr) == sorted(
            result.target.changes, key=repr
        )


def test_same_schema_zero_total(tmp_path: Path) -> None:
    import sqlite3

    paths = [tmp_path / f"{i}.db" for i in range(3)]
    for path in paths:
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE x (id INTEGER)")
    report = build_team(str(paths[0]), [("A", str(paths[1])), ("B", str(paths[2]))])
    assert report.total == 0
    assert all(report.share(g) == 0 for g in report.groups)
    assert not report.overlaps


def test_named_snapshot_validation() -> None:
    assert parse_spec("Jane Doe=path=a.db") == ("Jane Doe", "path=a.db")
    for invalid in ("", "Alice", "=foo.db", "Bob=", "A\nB=file.db"):
        with pytest.raises(ValueError):
            parse_spec(invalid)
    with demo_team() as (baseline, named, _):
        with pytest.raises(ValueError, match="at least two"):
            build_team(baseline, named[:1])
        with pytest.raises(ValueError, match="unique"):
            build_team(baseline, [named[0], ("ALICE", named[1][1])])
        with pytest.raises(ValueError, match="distinct"):
            build_team(baseline, [named[0], ("Bob", baseline)])


def test_team_reports(tmp_path: Path) -> None:
    with demo_team() as (baseline, named, target):
        report = build_team(baseline, named, target)
        data = json.loads(render_team(report, "json"))
        assert data["mode"] == "target_matches"
        assert data["total_findings"] == report.total
        assert data["groups"][0]["counts"] == report.groups[0].counts
        assert "not authorship" in data["attribution_note"]
        for fmt in ("json", "text", "markdown", "migration"):
            output = tmp_path / fmt
            write_team(str(output), report, fmt)
            assert output.read_text() == render_team(report, fmt)
            with pytest.raises(FileExistsError):
                write_team(str(output), report, fmt)
        original = Path(baseline).read_bytes()
        with pytest.raises(FileExistsError):
            write_team(baseline, report, "json")
        assert Path(baseline).read_bytes() == original
        preview = render_team(report, "migration")
        assert all(line.startswith("--") for line in preview.splitlines())
        with pytest.raises(ValueError, match="target"):
            render_team(build_team(baseline, named), "migration")


def test_team_cli(capsys: pytest.CaptureFixture, tmp_path: Path) -> None:
    assert main(["--team-demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "target_matches"
    with demo_team() as (baseline, named, target):
        args = [
            baseline,
            "--contributor",
            f"Alice={named[0][1]}",
            "--contributor",
            f"Bob={named[1][1]}",
        ]
        assert main([*args, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["mode"] == "independent_snapshots"
        output = tmp_path / "team.json"
        assert main([baseline, target, *args[1:], "--json", "--output", str(output)]) == 0
        assert json.loads(output.read_text())["mode"] == "target_matches"
        assert main([*args, "--format", "migration"]) == 2


def test_team_tui_bars_filter_selection_and_export(tmp_path: Path) -> None:
    async def exercise() -> None:
        with demo_team() as (baseline, named, target):
            report = build_team(baseline, named, target)
            assert report.target is not None
            app = DBDiffApp(report.target, team=report)
            async with app.run_test(size=(110, 36)) as pilot:
                await pilot.pause()
                assert app.query_one(Tabs).active == "contributors"
                summary = app.query_one("#team-summary", DataTable)
                findings = app.query_one("#team-findings", DataTable)
                assert summary.row_count == 4
                assert findings.row_count == 2
                assert "█" in summary.get_row_at(0)[-1].plain
                await pilot.press("down")
                await pilot.pause()
                assert app.team_group == 1
                assert all(f.candidates == ("Bob",) for f in app.team_findings)
                await pilot.press("enter")
                await pilot.pause()
                assert app.focused is findings
                app.query_one("#search", Input).value = "archive"
                await pilot.pause()
                assert findings.row_count == 1
                await pilot.press("e")
                await pilot.pause()
                assert app.query_one(Tabs).active == "export"
                path = tmp_path / "team.json"
                field = app.query_one("#export-path", Input)
                field.value = str(path)
                field.focus()
                await pilot.press("enter")
                await pilot.pause()
                assert json.loads(path.read_text())["total_findings"] == report.total

    asyncio.run(exercise())
