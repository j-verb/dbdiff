"""Keyboard-first Textual browser with Codelex-inspired styling."""
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, Label, Static
from .model import Comparison

class DBDiffApp(App[None]):
    TITLE = "DBDiff"
    SUB_TITLE = "SQLite schema comparison · read only"
    CSS = """
    Screen { background: #101820; color: #c0caf5; }
    Header { background: #182433; color: #73daca; }
    #summary { height: 5; background: #182433; padding: 1 2; }
    #paths { color: #a9b1d6; }
    #counts { color: #73daca; text-style: bold; }
    #main { height: 1fr; }
    #changes { width: 60%; border: round #374659; }
    #details { width: 40%; border: round #374659; padding: 1; overflow: auto; }
    #detail-title { color: #7aa2f7; text-style: bold; }
    DataTable { background: #101820; }
    DataTable > .datatable--cursor { background: #26374a; }
    Footer { background: #182433; }
    """
    BINDINGS = [("q", "quit", "Quit"), ("j", "down", "Down"),
                ("k", "up", "Up"), ("e", "export", "Export JSON")]

    def __init__(self, comparison: Comparison) -> None:
        super().__init__()
        self.comparison = comparison

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="summary"):
            yield Label(f"SOURCE  {self.comparison.source}\nTARGET  {self.comparison.target}", id="paths")
            counts = self.comparison.counts
            yield Label(f"+ {counts['added']} added    ~ {counts['modified']} modified    "
                        f"- {counts['removed']} removed", id="counts")
        with Horizontal(id="main"):
            yield DataTable(id="changes", cursor_type="row")
            with Vertical(id="details"):
                yield Static("Select a change", id="detail-title")
                yield Static("Details appear here.", id="detail-body")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#changes", DataTable)
        table.add_columns("Change", "Kind", "Object")
        for index, change in enumerate(self.comparison.changes):
            symbol = {"added": "+", "removed": "-", "modified": "~"}[change.status]
            table.add_row(symbol, change.kind, change.path, key=str(index))
        table.focus()
        if self.comparison.changes:
            self._show_change(0)
        else:
            self.query_one("#detail-body", Static).update("No schema differences found.")

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key.value is not None:
            self._show_change(int(event.row_key.value))

    def _show_change(self, index: int) -> None:
        change = self.comparison.changes[index]
        self.query_one("#detail-title", Static).update(
            f"{change.status.upper()} · {change.kind} · {change.path}")
        self.query_one("#detail-body", Static).update(
            f"BEFORE\n{change.before or '—'}\n\nAFTER\n{change.after or '—'}")

    def action_down(self) -> None:
        self.query_one(DataTable).action_cursor_down()

    def action_up(self) -> None:
        self.query_one(DataTable).action_cursor_up()

    def action_export(self) -> None:
        self.notify("Use 'dbdiff SOURCE TARGET --json' to export safely", timeout=5)
