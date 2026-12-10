"""Decide whether the nightly OSM sync PR may merge itself.

Usage:
    python -m pipeline.sync_gate --root . --summary sync-summary.json \
        --report sync-report.md --out sync-gate.json

The sync PR merges itself when every check below passes, and waits for a
person when any fails. The checks compare each record file the sync changed
with the same file on the base (by default HEAD, the main branch the sync ran
on), so they judge what the sync wrote rather than trusting it:

- no record file is deleted, and no review in reviews/ is lost (a merge
  moves a dropped record's reviews to the record it keeps);
- no value from a traveller, a contributor, an owner or a community report
  changes or goes (a fact, or the name, location, kind, status or description,
  whose fact_sources entry is not "osm" or "overture"), unless its record became a tombstone and the
  record it merged into holds the same value;
- the fields sync never sets (reopens, description, owner_verified, rating,
  last_confirmed) stay as they were, apart from the rating and
  last_confirmed pipeline.merge recomputes on a record that took in a
  tombstone, and status changes only to merged
  (custody merged two records), from open to closed with fact_sources.status
  "osm" (OSM marks the place closed), or back to open from such a close;
- at most MAX_TRUE_TO_FALSE facts turn from true to false;
- at most MAX_KIND_CHANGES records change kind;
- at most MAX_FAR_MOVES records move more than FAR_MOVE_M;
- at most MAX_MERGES records become tombstones and MAX_CLOSES are closed;
- the sync changed under MAX_CHANGE_PERCENT of records.

The limits come from the syncs merged between October and December 2026.
An ordinary night had at most 5 kind changes, 1 fact turned from true to
false and no move over 1 km, so it passes. A broken extract, a mass edit in
OSM, or the first sync after a change to the tag mapping (two such nights
had 137 and 804 kind changes) waits for a person.

With --target REF the checks compare two commits instead of the working tree,
which is how the limits were measured on past syncs.
"""

import argparse
import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .common import write_text

# Sources sync keeps as they are. overture is a gap fill OSM replaces, so it is not protected.
PROTECTED_SOURCES = frozenset({"feedback", "contributed", "owner", "community_report"})
# Fields that never come from OSM.
SYNC_NEVER_SETS = ("reopens", "description", "owner_verified", "rating", "last_confirmed")
# Of those, the ones pipeline.merge recomputes on the record it keeps.
MERGE_SETS = ("rating", "last_confirmed")

MAX_CHANGE_PERCENT = 10.0
MAX_TRUE_TO_FALSE = 50
MAX_KIND_CHANGES = 25
FAR_MOVE_M = 1000
MAX_FAR_MOVES = 10
# Records the sync merged into another (custody) or closed because OSM did.
MAX_MERGES = 20
MAX_CLOSES = 20
# Problems listed in the report, so it stays under GitHub's PR body limit.
MAX_PROBLEMS_LISTED = 30


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class GateResult:
    checks: list[Check] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def changed_files(root: Path, base: str, target: str | None, folder: str = "places") -> list[tuple[str, str]]:
    """(status letter, path) for each file under folder that differs between base and target or the working tree."""
    spec = [base, target] if target else [base]
    out = [
        (line[0], line.split("\t", 1)[1])
        for line in git(root, "diff", "--name-status", "--no-renames", *spec, "--", folder).splitlines()
        if line
    ]
    if not target:
        out += [("A", p) for p in git(root, "ls-files", "--others", "--exclude-standard", "--", folder).splitlines() if p]
    return out


def review_ids(root: Path, ref: str | None, path: str) -> set[str]:
    """The review ids in one reviews/ file at ref (or the working tree), empty when it is not there."""
    if ref is None:
        p = root / path
        text = p.read_text(encoding="utf-8") if p.exists() else ""
    else:
        try:
            text = git(root, "show", f"{ref}:{path}")
        except subprocess.CalledProcessError:
            text = ""
    return {json.loads(line)["id"] for line in text.splitlines() if line.strip()}


def read_at(root: Path, ref: str | None, path: str) -> dict | None:
    """The record at path in ref, or in the working tree when ref is None. None when it is not there."""
    if ref is None:
        p = root / path
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    try:
        return json.loads(git(root, "show", f"{ref}:{path}"))
    except subprocess.CalledProcessError:
        return None


# fact_sources keys that name a top-level field rather than a fact.
TOP_LEVEL_KEYS = ("name", "location", "kind", "status", "description")


def value_of(record: dict, key: str):
    if key in TOP_LEVEL_KEYS:
        return record.get(key)
    return record.get("facts", {}).get(key)


def distance_m(a: dict, b: dict) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def osm_status_change(old: dict, new: dict) -> bool:
    """The two status changes sync makes: closed because OSM marks the place closed, and open again when it comes back."""
    pair = (old.get("status"), new.get("status"))
    if pair == ("open", "closed"):
        return new.get("fact_sources", {}).get("status") == "osm"
    if pair == ("closed", "open"):
        return old.get("fact_sources", {}).get("status") == "osm"
    return False


def record_path(record_id: str) -> str:
    return f"places/{record_id[-2:].lower()}/{record_id}.json"


def check(root: Path, base: str = "HEAD", target: str | None = None, change_percent: float | None = None) -> GateResult:
    """Run every check on the record files changed between base and target (or the working tree)."""
    root = Path(root)
    result = GateResult()
    deleted, protected, fields, status = [], [], [], []
    true_to_false = kind_changes = merges = closes = 0
    far: list[str] = []
    after_cache: dict[str, dict | None] = {}

    def after(path: str) -> dict | None:
        if path not in after_cache:
            after_cache[path] = read_at(root, target, path)
        return after_cache[path]

    changed = changed_files(root, base, target)
    # Records that took in a tombstone this run: pipeline.merge recomputes their rating and last_confirmed.
    merge_targets = set()
    for letter, path in changed:
        new = after(path) if letter == "M" else None
        if new and new.get("status") == "merged" and new.get("merged_into"):
            old = read_at(root, base, path)
            if old and old.get("status") != "merged":
                merge_targets.add(new["merged_into"])

    for letter, path in changed:
        if letter == "D":
            deleted.append(path)
            continue
        if letter != "M":
            continue
        old, new = read_at(root, base, path), after(path)
        if old is None or new is None:
            continue
        rid = old["id"]
        tomb = new.get("status") == "merged" and old.get("status") != "merged"
        kept = after(record_path(new["merged_into"])) if tomb and new.get("merged_into") else None
        for key, source in old.get("fact_sources", {}).items():
            if source not in PROTECTED_SOURCES:
                continue
            if tomb:
                if kept is None or value_of(kept, key) != value_of(old, key):
                    protected.append(f"`{rid}` {key} ({source}) did not reach the record it merged into")
            elif new.get("fact_sources", {}).get(key) != source or value_of(new, key) != value_of(old, key):
                protected.append(f"`{rid}` {key} ({source})")
        if tomb:
            merges += 1
            continue
        if (old.get("status"), new.get("status")) == ("open", "closed"):
            closes += 1
        for name in SYNC_NEVER_SETS:
            if name in MERGE_SETS and rid in merge_targets:
                continue
            if old.get(name) != new.get(name):
                fields.append(f"`{rid}` {name}")
        if old.get("status") != new.get("status") and not osm_status_change(old, new):
            status.append(f"`{rid}` {old.get('status')} to {new.get('status')}")
        if old.get("kind") != new.get("kind"):
            kind_changes += 1
        for key, value in old.get("facts", {}).items():
            if value is True and new.get("facts", {}).get(key) is False:
                true_to_false += 1
        if old.get("location") and new.get("location") and distance_m(old["location"], new["location"]) > FAR_MOVE_M:
            far.append(f"`{rid}` {distance_m(old['location'], new['location']) / 1000:.1f} km")

    # A merge moves a dropped record's reviews to the record it keeps: none may be lost.
    before_reviews: set[str] = set()
    after_reviews: set[str] = set()
    for _, path in changed_files(root, base, target, "reviews"):
        before_reviews |= review_ids(root, base, path)
        after_reviews |= review_ids(root, target, path)
    lost_reviews = sorted(before_reviews - after_reviews)

    def add(name: str, passed: bool, detail: str, items: list[str] = ()):
        result.checks.append(Check(name, passed, detail))
        if not passed:
            room = MAX_PROBLEMS_LISTED - len(result.problems)
            result.problems += [f"{name}: {item}" for item in items[: max(room, 0)]]

    add("No record file deleted", not deleted, f"{len(deleted)} deleted", deleted)
    add("No review lost", not lost_reviews, f"{len(lost_reviews)} lost", lost_reviews)
    add("Travellers', contributors' and owners' values kept", not protected, f"{len(protected)} changed", protected)
    add("Fields sync never sets left alone", not fields and not status, f"{len(fields) + len(status)} changed", fields + status)
    add("Facts turned from true to false", true_to_false <= MAX_TRUE_TO_FALSE, f"{true_to_false}, limit {MAX_TRUE_TO_FALSE}")
    add("Kind changes", kind_changes <= MAX_KIND_CHANGES, f"{kind_changes}, limit {MAX_KIND_CHANGES}")
    add(
        f"Records moved over {FAR_MOVE_M / 1000:g} km",
        len(far) <= MAX_FAR_MOVES,
        f"{len(far)}, limit {MAX_FAR_MOVES}",
        far,
    )
    add("Records merged into another", merges <= MAX_MERGES, f"{merges}, limit {MAX_MERGES}")
    add("Records closed because OSM marks them closed", closes <= MAX_CLOSES, f"{closes}, limit {MAX_CLOSES}")
    if change_percent is not None:
        add("Records changed", change_percent < MAX_CHANGE_PERCENT, f"{change_percent:.2f}%, limit {MAX_CHANGE_PERCENT:g}%")
    return result


def render(result: GateResult) -> str:
    lines = ["## Merge checks", ""]
    lines.append(
        "Every check passed, so the PR merges itself once CI passes."
        if result.passed
        else "A check failed, so the PR waits for a person."
    )
    lines += ["", "| Check | Result | |", "|---|---|---|"]
    lines += [f"| {c.name} | {c.detail} | {'pass' if c.passed else '**fail**'} |" for c in result.checks]
    if result.problems:
        lines += ["", *[f"- {p}" for p in result.problems]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--base", default="HEAD", help="git ref the sync ran on")
    parser.add_argument("--target", help="compare base with this ref instead of the working tree")
    parser.add_argument("--summary", type=Path, help="sync summary JSON, for change_percent")
    parser.add_argument("--report", type=Path, help="append the checks to this report")
    parser.add_argument("--out", type=Path, help="write the result as JSON here")
    args = parser.parse_args(argv)

    percent = json.loads(args.summary.read_text())["change_percent"] if args.summary else None
    result = check(args.root, args.base, args.target, percent)
    if args.report:
        text = args.report.read_text(encoding="utf-8") if args.report.exists() else ""
        write_text(args.report, text.rstrip("\n") + "\n\n" + render(result))
    out = {
        "auto_merge": result.passed,
        "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in result.checks],
        "problems": result.problems,
    }
    if args.out:
        write_text(args.out, json.dumps(out, indent=2) + "\n")
    print(json.dumps(out), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
