"""Keyboard-first Textual browser with Codelex-inspired styling."""

from difflib import unified_diff
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Input, Label, Select, Static, Tab, Tabs

from .contributors import Finding, TeamReport, write_team
from .model import Comparison
from .reports import FORMATS, filtered_changes, migration_preview, write_report

TABS = (
    ("Overview", "overview"),
    ("Tables", "tables"),
    ("Columns", "columns"),
    ("Indexes", "indexes"),
    ("Constraints", "constraints"),
    ("SQL Diff", "sql"),
    ("Contributors", "contributors"),
    ("Migration", "migration"),
    ("Export", "export"),
)
COLORS = {"added": "#9ece6a", "removed": "#f7768e", "modified": "#e0af68"}


class DBDiffApp(App[None]):
    TITLE = "DBDiff 0.4.0"
    SUB_TITLE = "SQLite · read only"
    CSS = """
    Screen { background: #101820; color: #c0caf5; }
    Header { background: #182433; color: #73daca; }
    #paths { height: 2; color: #a9b1d6; padding: 0 1; }
    #counts { height: 1; color: #73daca; padding: 0 1; }
    Tabs { background: #182433; }
    #filters { height: 3; }
    #search { width: 2fr; }
    #status { width: 1fr; }
    #results { height: 1fr; }
    #changes { height: 2fr; border: round #374659; }
    #detail-title { height: 1; color: #7aa2f7; }
    #details { height: 3fr; }
    .side { width: 1fr; border: round #374659; padding: 0 1; }
    .heading { color: #73daca; text-style: bold; height: 1; }
    #unified { height: 3fr; border: round #374659; padding: 0 1; }
    #special { height: 1fr; border: round #374659; padding: 1; }
    #export-panel { height: 1fr; padding: 1; }
    #export-format { width: 1fr; }
    #team-panel { height: 1fr; }
    #team-note { height: 2; color: #a9b1d6; padding: 0 1; }
    #team-summary { height: 7; border: round #374659; }
    #team-findings { height: 6; border: round #374659; }
    #team-detail { height: 1fr; min-height: 6; border: round #374659; padding: 0 1; }
    #team-hint { padding: 1; }
    DataTable { background: #101820; }
    DataTable > .datatable--cursor { background: #26374a; }
    Footer { background: #182433; }
    """
    BINDINGS: ClassVar = [
        Binding("q", "quit", "Quit"),
        Binding("j", "down", "Down", show=False),
        Binding("k", "up", "Up", show=False),
        Binding("/", "search", "Search"),
        Binding("]", "next_tab", "Next tab"),
        Binding("[", "previous_tab", "Prev tab"),
        Binding("e", "export", "Export"),
        Binding("c", "contributors", "Team"),
        Binding("escape", "table_focus", "Results"),
    ]

    def __init__(self, comparison: Comparison, team: TeamReport | None = None) -> None:
        super().__init__()
        self.comparison = comparison
        self.sub_title = f"{comparison.backend} · read only"
        self.team = team
        self.team_group = 0
        self.team_findings: tuple[Finding, ...] = ()
        self.visible_changes = comparison.changes
        self.category = "overview"

    def compose(self) -> ComposeResult:
        yield Header()
        yield Label(
            Text(f"SOURCE  {self.comparison.source}\nTARGET  {self.comparison.target}"), id="paths"
        )
        counts = self.comparison.counts
        summary = Text()
        for key, symbol in (("added", "+"), ("modified", "~"), ("removed", "−")):
            summary.append(f" {symbol} {counts[key]} {key}  ", style=COLORS[key])
        yield Label(summary, id="counts")
        yield Tabs(*(Tab(title, id=key) for title, key in TABS), id="tabs")
        with Horizontal(id="filters"):
            yield Input(placeholder="Search names, types, SQL…", id="search")
            yield Select(
                [(v.title(), v) for v in ("all", "added", "modified", "removed")],
                value="all",
                allow_blank=False,
                id="status",
            )
        with Vertical(id="results"):
            yield DataTable(id="changes", cursor_type="row")
            yield Static("Select a change", id="detail-title")
            with Horizontal(id="details"):
                with VerticalScroll(classes="side"):
                    yield Static("SOURCE / BEFORE", classes="heading")
                    yield Static("", id="before")
                with VerticalScroll(classes="side"):
                    yield Static("TARGET / AFTER", classes="heading")
                    yield Static("", id="after")
            with VerticalScroll(id="unified"):
                yield Static("", id="diff")
        with VerticalScroll(id="team-panel"):
            if self.team is None:
                yield Static(
                    "No contributor snapshots supplied. Run dbdiff --team-demo or use "
                    "--contributor 'Name=snapshot.db' twice with a common baseline.",
                    id="team-hint",
                )
            else:
                mode = (
                    "Target findings · exact snapshot matches, not proof of authorship"
                    if self.team.target
                    else "Independent snapshot findings · shared findings counted per snapshot"
                )
                yield Label(
                    Text(
                        f"{mode}\n{self.team.total} findings · "
                        f"{len(self.team.overlaps)} overlapping object keys"
                    ),
                    id="team-note",
                )
                yield DataTable(id="team-summary", cursor_type="row")
                yield DataTable(id="team-findings", cursor_type="row")
                with VerticalScroll(id="team-detail"):
                    yield Static("", id="team-detail-body")
        with VerticalScroll(id="special"):
            yield Static(
                Text(
                    "Supply a target snapshot for a team migration preview."
                    if self.team and self.team.target is None
                    else migration_preview(self.comparison)
                ),
                id="preview",
            )
        with Vertical(id="export-panel"):
            yield Label(
                "Export all contributor findings and snapshots (or target migration preview)."
                if self.team
                else "Export the complete comparison (not just filtered results)."
            )
            yield Select(
                [
                    (v.title(), v)
                    for v in FORMATS
                    if not (self.team and self.team.target is None and v == "migration")
                ],
                value="json",
                allow_blank=False,
                id="export-format",
            )
            yield Input(placeholder="New file path; Enter saves (no overwrite)", id="export-path")
            yield Static("", id="export-message")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#changes", DataTable).add_columns("Change", "Kind", "Object")
        if self.team is not None:
            summary = self.query_one("#team-summary", DataTable)
            summary.add_columns("Contributor / match", "+", "~", "-", "Total", "Share", "Bar")
            for i, group in enumerate(self.team.groups):
                counts = group.counts
                percent = self.team.share(group)
                fill = round(percent * 12 / 100)
                if percent and not fill:
                    fill = 1
                style = (
                    "#a9b1d6"
                    if group.classification == "no snapshot match"
                    else "#e0af68"
                    if group.classification == "multiple snapshot matches"
                    else "#73daca"
                )
                name = group.name
                if group.classification == "single snapshot match":
                    name = "Match: " + name
                bar = Text("█" * fill, style=style)
                bar.append("░" * (12 - fill), style="#374659")
                summary.add_row(
                    Text(name),
                    Text(str(counts["added"]), style=COLORS["added"]),
                    Text(str(counts["modified"]), style=COLORS["modified"]),
                    Text(str(counts["removed"]), style=COLORS["removed"]),
                    str(len(group.findings)),
                    f"{percent:.1f}%",
                    bar,
                    key=str(i),
                )
            self.query_one("#team-findings", DataTable).add_columns("Change", "Kind", "Object")
            self.query_one(Tabs).active = "contributors"
            self.show_category("contributors")
            summary.focus()
        else:
            self.show_category("overview")
            self.query_one("#changes", DataTable).focus()

    def show_category(self, category: str) -> None:
        self.category = category
        special = category in {"migration", "export", "contributors"}
        self.query_one("#filters").display = not special or (
            category == "contributors" and self.team is not None
        )
        self.query_one("#results").display = not special
        self.query_one("#team-panel").display = category == "contributors"
        self.query_one("#special").display = category == "migration"
        self.query_one("#export-panel").display = category == "export"
        self.query_one("#details").display = category != "sql"
        self.query_one("#unified").display = category == "sql"
        if not special:
            self.refresh_results()
        elif category == "export":
            self.query_one("#export-path", Input).focus()
        elif category == "contributors" and self.team is not None:
            self.refresh_team()
            self.query_one("#team-summary", DataTable).focus()

    def on_tabs_tab_activated(self, event: Tabs.TabActivated) -> None:
        if event.tab.id and self.is_mounted:
            self.show_category(event.tab.id)

    def refresh_results(self) -> None:
        if self.category == "contributors":
            self.refresh_team()
            return
        if self.category in {"migration", "export"}:
            return
        status = self.query_one("#status", Select).value
        search = self.query_one("#search", Input).value
        self.visible_changes = filtered_changes(self.comparison, self.category, str(status), search)
        table = self.query_one("#changes", DataTable)
        table.clear()
        for i, change in enumerate(self.visible_changes):
            symbol = {"added": "+", "removed": "−", "modified": "~"}[change.status]
            table.add_row(
                Text(symbol, style=COLORS[change.status]),
                Text(change.kind),
                Text(change.path),
                key=str(i),
            )
        if self.visible_changes:
            self.show_change(0)
        else:
            self.query_one("#detail-title", Static).update("No matching differences")
            for key in ("before", "after", "diff"):
                self.query_one(f"#{key}", Static).update("")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search" and self.is_mounted:
            self.refresh_results()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "status" and self.is_mounted:
            self.refresh_results()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        index = int(key)
        if event.data_table.id == "team-summary" and self.team is not None:
            if 0 <= index < len(self.team.groups):
                self.team_group = index
                self.refresh_team()
        elif event.data_table.id == "team-findings":
            if 0 <= index < len(self.team_findings):
                self.show_team_finding(index)
        elif event.data_table.id == "changes" and 0 <= index < len(self.visible_changes):
            self.show_change(index)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id == "team-summary":
            self.query_one("#team-findings", DataTable).focus()

    def refresh_team(self) -> None:
        if self.team is None or self.category != "contributors":
            return
        status = str(self.query_one("#status", Select).value)
        query = self.query_one("#search", Input).value.casefold().strip()
        group = self.team.groups[self.team_group]
        self.team_findings = tuple(
            f
            for f in group.findings
            if (status == "all" or f.change.status == status)
            and query
            in " ".join(
                (
                    f.change.path,
                    f.change.kind,
                    f.change.before or "",
                    f.change.after or "",
                    *f.candidates,
                )
            ).casefold()
        )
        table = self.query_one("#team-findings", DataTable)
        table.clear()
        for i, finding in enumerate(self.team_findings):
            c = finding.change
            symbol = {"added": "+", "removed": "−", "modified": "~"}[c.status]
            table.add_row(
                Text(symbol, style=COLORS[c.status]), Text(c.kind), Text(c.path), key=str(i)
            )
        self.show_team_finding(0 if self.team_findings else None)

    def show_team_finding(self, index: int | None) -> None:
        if self.team is None:
            return
        group = self.team.groups[self.team_group]
        detail = Text(
            f"{group.name} · {group.classification} · "
            f"{len(self.team_findings)}/{len(group.findings)} findings\n",
            style="#73daca",
        )
        if index is not None:
            f = self.team_findings[index]
            c = f.change
            detail.append(f"{c.status.upper()} {c.kind} · {c.path}\n", style=COLORS[c.status])
            detail.append("Snapshot matches: " + (", ".join(f.candidates) or "none") + "\n")
            detail.append("BEFORE\n" + (c.before or "—") + "\n")
            detail.append("AFTER\n" + (c.after or "—") + "\n")
        else:
            detail.append("No matching findings.\n")
        detail.append("\nOVERLAPS (review; not proven conflicts)\n", style="#e0af68")
        for overlap in self.team.overlaps:
            detail.append(
                f"{overlap.kind} {overlap.path}: {overlap.classification} "
                f"({', '.join(overlap.contributors)})\n"
            )
        if not self.team.overlaps:
            detail.append("None detected.\n")
        self.query_one("#team-detail-body", Static).update(detail)

    def show_change(self, index: int) -> None:
        change = self.visible_changes[index]
        self.query_one("#detail-title", Static).update(
            Text(
                f"{change.status.upper()} · {change.kind} · {change.path}",
                style=COLORS[change.status],
            )
        )
        self.query_one("#before", Static).update(Text(change.before or "—"))
        self.query_one("#after", Static).update(Text(change.after or "—"))
        diff = Text()
        for line in unified_diff(
            (change.before or "").splitlines(),
            (change.after or "").splitlines(),
            fromfile="source",
            tofile="target",
            lineterm="",
        ):
            color = (
                COLORS["added"]
                if line.startswith("+")
                else (COLORS["removed"] if line.startswith("-") else "#c0caf5")
            )
            diff.append(line + "\n", style=color)
        self.query_one("#diff", Static).update(diff)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "export-path":
            self.action_table_focus()
            return
        try:
            if not event.value.strip():
                raise ValueError("Enter a new report filename")
            fmt = str(self.query_one("#export-format", Select).value)
            if self.team is not None:
                write_team(event.value, self.team, fmt)
            else:
                write_report(event.value, self.comparison, fmt)
            message = f"Saved {event.value}"
        except (OSError, ValueError) as exc:
            message = f"Export failed: {exc}"
        self.query_one("#export-message", Static).update(Text(message))

    def action_down(self) -> None:
        if self.category == "contributors":
            if isinstance(self.focused, DataTable):
                self.focused.action_cursor_down()
        elif self.category not in {"migration", "export"}:
            self.query_one("#changes", DataTable).action_cursor_down()

    def action_up(self) -> None:
        if self.category == "contributors":
            if isinstance(self.focused, DataTable):
                self.focused.action_cursor_up()
        elif self.category not in {"migration", "export"}:
            self.query_one("#changes", DataTable).action_cursor_up()

    def action_search(self) -> None:
        if self.category not in {"migration", "export"} and (
            self.category != "contributors" or self.team is not None
        ):
            self.query_one("#search", Input).focus()

    def action_table_focus(self) -> None:
        if self.category == "contributors" and self.team is not None:
            self.query_one("#team-summary", DataTable).focus()
        elif self.category not in {"migration", "export", "contributors"}:
            self.query_one("#changes", DataTable).focus()
        else:
            self.query_one(Tabs).focus()

    def action_contributors(self) -> None:
        self.query_one(Tabs).active = "contributors"

    def action_export(self) -> None:
        self.query_one(Tabs).active = "export"

    def action_next_tab(self) -> None:
        self._move_tab(1)

    def action_previous_tab(self) -> None:
        self._move_tab(-1)

    def _move_tab(self, offset: int) -> None:
        keys = [key for _, key in TABS]
        self.query_one(Tabs).active = keys[(keys.index(self.category) + offset) % len(keys)]
