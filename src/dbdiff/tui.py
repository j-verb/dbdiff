"""Keyboard-first Textual browser with Codelex-inspired styling."""

from difflib import unified_diff
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Input, Label, Select, Static, Tab, Tabs

from .model import Comparison
from .reports import FORMATS, filtered_changes, migration_preview, write_report

TABS = (
    ("Overview", "overview"),
    ("Tables", "tables"),
    ("Columns", "columns"),
    ("Indexes", "indexes"),
    ("Constraints", "constraints"),
    ("SQL Diff", "sql"),
    ("Migration", "migration"),
    ("Export", "export"),
)
COLORS = {"added": "#9ece6a", "removed": "#f7768e", "modified": "#e0af68"}


class DBDiffApp(App[None]):
    TITLE = "DBDiff 0.2.0"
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
        Binding("escape", "table_focus", "Results"),
    ]

    def __init__(self, comparison: Comparison) -> None:
        super().__init__()
        self.comparison = comparison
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
        with VerticalScroll(id="special"):
            yield Static(Text(migration_preview(self.comparison)), id="preview")
        with Vertical(id="export-panel"):
            yield Label("Export the complete comparison (not just filtered results).")
            yield Select(
                [(v.title(), v) for v in FORMATS],
                value="json",
                allow_blank=False,
                id="export-format",
            )
            yield Input(placeholder="New file path; Enter saves (no overwrite)", id="export-path")
            yield Static("", id="export-message")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("Change", "Kind", "Object")
        self.show_category("overview")
        self.query_one(DataTable).focus()

    def show_category(self, category: str) -> None:
        self.category = category
        special = category in {"migration", "export"}
        self.query_one("#filters").display = not special
        self.query_one("#results").display = not special
        self.query_one("#special").display = category == "migration"
        self.query_one("#export-panel").display = category == "export"
        self.query_one("#details").display = category != "sql"
        self.query_one("#unified").display = category == "sql"
        if not special:
            self.refresh_results()
        elif category == "export":
            self.query_one("#export-path", Input).focus()

    def on_tabs_tab_activated(self, event: Tabs.TabActivated) -> None:
        if event.tab.id and self.is_mounted:
            self.show_category(event.tab.id)

    def refresh_results(self) -> None:
        if self.category in {"migration", "export"}:
            return
        status = self.query_one("#status", Select).value
        search = self.query_one("#search", Input).value
        self.visible_changes = filtered_changes(self.comparison, self.category, str(status), search)
        table = self.query_one(DataTable)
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
        if key is not None and 0 <= int(key) < len(self.visible_changes):
            self.show_change(int(key))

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
            write_report(event.value, self.comparison, fmt)
            message = f"Saved {event.value}"
        except (OSError, ValueError) as exc:
            message = f"Export failed: {exc}"
        self.query_one("#export-message", Static).update(Text(message))

    def action_down(self) -> None:
        if self.category not in {"migration", "export"}:
            self.query_one(DataTable).action_cursor_down()

    def action_up(self) -> None:
        if self.category not in {"migration", "export"}:
            self.query_one(DataTable).action_cursor_up()

    def action_search(self) -> None:
        if self.category not in {"migration", "export"}:
            self.query_one("#search", Input).focus()

    def action_table_focus(self) -> None:
        if self.category not in {"migration", "export"}:
            self.query_one(DataTable).focus()
        else:
            self.query_one(Tabs).focus()

    def action_export(self) -> None:
        self.query_one(Tabs).active = "export"

    def action_next_tab(self) -> None:
        self._move_tab(1)

    def action_previous_tab(self) -> None:
        self._move_tab(-1)

    def _move_tab(self, offset: int) -> None:
        keys = [key for _, key in TABS]
        self.query_one(Tabs).active = keys[(keys.index(self.category) + offset) % len(keys)]
