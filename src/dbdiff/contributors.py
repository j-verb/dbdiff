"""Compare named snapshots against a common baseline; never infer authorship."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from .compare import compare_schemas
from .model import Change, Comparison
from .reports import render_report
from .sqlite import load_schema


@dataclass(frozen=True)
class Snapshot:
    name: str
    comparison: Comparison


@dataclass(frozen=True)
class Finding:
    change: Change
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class Group:
    name: str
    classification: str
    findings: tuple[Finding, ...]

    @property
    def counts(self) -> dict[str, int]:
        return {
            status: sum(f.change.status == status for f in self.findings)
            for status in ("added", "modified", "removed")
        }


@dataclass(frozen=True)
class Overlap:
    kind: str
    path: str
    contributors: tuple[str, ...]
    classification: str


@dataclass(frozen=True)
class TeamReport:
    baseline: str
    snapshots: tuple[Snapshot, ...]
    target: Comparison | None
    groups: tuple[Group, ...]
    overlaps: tuple[Overlap, ...]

    @property
    def total(self) -> int:
        return sum(len(g.findings) for g in self.groups)

    @property
    def mode(self) -> str:
        return "target_matches" if self.target is not None else "independent_snapshots"

    def share(self, group: Group) -> float:
        return 100 * len(group.findings) / self.total if self.total else 0.0


def parse_spec(spec: str) -> tuple[str, str]:
    name, sep, path = spec.partition("=")
    name = name.strip()
    if not sep or not name or not path.strip():
        raise ValueError("Use --contributor 'Name=path/to/snapshot.db'")
    if any(not c.isprintable() for c in name):
        raise ValueError("Contributor names must be printable")
    return name, path


def build_team(
    baseline: str, named_paths: list[tuple[str, str]], target: str | None = None
) -> TeamReport:
    if len(named_paths) < 2:
        raise ValueError("Supply at least two named contributor snapshots")
    names = [name.casefold() for name, _ in named_paths]
    if len(set(names)) != len(names):
        raise ValueError("Contributor names must be unique (case-insensitive)")
    locations = [Path(baseline).expanduser().resolve()]
    locations.extend(Path(path).expanduser().resolve() for _, path in named_paths)
    if len(set(locations)) != len(locations):
        raise ValueError("Baseline and contributor snapshots must be distinct files")
    base_schema = load_schema(baseline)
    snapshots = tuple(
        Snapshot(name, compare_schemas(base_schema, load_schema(path), baseline, path))
        for name, path in named_paths
    )
    merged = (
        compare_schemas(base_schema, load_schema(target), baseline, target)
        if target is not None
        else None
    )
    return compare_team(baseline, snapshots, merged)


def compare_team(
    baseline: str, snapshots: tuple[Snapshot, ...], target: Comparison | None = None
) -> TeamReport:
    # Overlap means same reported kind/path; it is not a semantic conflict detector.
    objects: dict[tuple[str, str], dict[str, Counter[Change]]] = defaultdict(dict)
    for snapshot in snapshots:
        for change in snapshot.comparison.changes:
            key = (change.kind, change.path)
            objects[key].setdefault(snapshot.name, Counter())[change] += 1
    overlaps = []
    for (kind, path), by_name in sorted(objects.items()):
        if len(by_name) < 2:
            continue
        counts = list(by_name.values())
        same = all(c == counts[0] for c in counts[1:])
        overlaps.append(
            Overlap(kind, path, tuple(by_name), "same findings" if same else "divergent; review")
        )
    if target is None:
        groups = tuple(
            Group(s.name, "snapshot", tuple(Finding(c, (s.name,)) for c in s.comparison.changes))
            for s in snapshots
        )
    else:
        counters = {s.name: Counter(s.comparison.changes) for s in snapshots}
        by_name_findings: dict[str, list[Finding]] = {s.name: [] for s in snapshots}
        shared: list[Finding] = []
        unknown: list[Finding] = []
        seen: Counter[Change] = Counter()
        for change in target.changes:
            seen[change] += 1
            matches = tuple(
                name for name, counter in counters.items() if counter[change] >= seen[change]
            )
            finding = Finding(change, matches)
            if len(matches) == 1:
                by_name_findings[matches[0]].append(finding)
            elif matches:
                shared.append(finding)
            else:
                unknown.append(finding)
        groups = tuple(
            Group(s.name, "single snapshot match", tuple(by_name_findings[s.name]))
            for s in snapshots
        ) + (
            Group("Shared matches", "multiple snapshot matches", tuple(shared)),
            Group("Unknown", "no snapshot match", tuple(unknown)),
        )
    return TeamReport(baseline, snapshots, target, groups, tuple(overlaps))


def render_team(report: TeamReport, fmt: str) -> str:
    if fmt == "migration":
        if report.target is None:
            raise ValueError("A team migration preview requires an explicit target snapshot")
        return render_report(report.target, "migration")
    if fmt == "json":
        data = asdict(report)
        data["mode"] = report.mode
        data["backend"] = report.snapshots[0].comparison.backend
        data["total_findings"] = report.total
        data["attribution_note"] = "Snapshot matches are evidence of similarity, not authorship."
        for item, group in zip(data["groups"], report.groups, strict=True):
            item.update(
                counts=group.counts,
                total=len(group.findings),
                share_percent=round(report.share(group), 2),
            )
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if fmt not in {"text", "markdown"}:
        raise ValueError(f"Unsupported report format: {fmt}")
    heading = "# " if fmt == "markdown" else ""
    lines = [
        heading + f"DBDiff {report.snapshots[0].comparison.backend} contributor comparison",
        "",
        "Snapshot matches are not verified authorship.",
        "Counts are schema findings, not distinct objects or activity over time.",
        "",
        f"    Baseline: {json.dumps(report.baseline)}",
        f"    Mode: {report.mode}",
        f"    Total findings: {report.total}",
        "",
    ]
    for group in report.groups:
        counts = group.counts
        lines.append(
            f"    {json.dumps(group.name)} ({group.classification}): "
            f"+{counts['added']} ~{counts['modified']} -{counts['removed']} "
            f"| {len(group.findings)} | {report.share(group):.1f}%"
        )
        for finding in group.findings:
            c = finding.change
            lines.append(
                f"      {c.status} {c.kind}: {json.dumps(c.path)} "
                f"matches={json.dumps(finding.candidates)}"
            )
            for tag, value in (("BEFORE", c.before), ("AFTER", c.after)):
                lines.append(f"        {tag}")
                lines.extend("        " + line for line in (value or "—").splitlines())
    lines.extend(["", heading + "Overlaps (same reported object; review manually)", ""])
    for overlap in report.overlaps:
        lines.append(
            f"    {overlap.kind}: {json.dumps(overlap.path)} — "
            f"{overlap.classification} — {json.dumps(overlap.contributors)}"
        )
    if not report.overlaps:
        lines.append("    None detected")
    lines.extend(["", heading + "Independent snapshot comparisons", ""])
    for snapshot in report.snapshots:
        lines.append(f"    Contributor: {json.dumps(snapshot.name)}")
        lines.extend(
            "    " + line for line in render_report(snapshot.comparison, "text").splitlines()
        )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_team(path: str, report: TeamReport, fmt: str) -> None:
    content = render_team(report, fmt)
    with Path(path).expanduser().open("x", encoding="utf-8") as handle:
        handle.write(content)
