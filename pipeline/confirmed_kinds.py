"""Kinds a person confirmed from a place's own website: moderation/confirmed_kinds.json.

OSM maps most farm and station stays as ordinary camp sites, and many names
don't say so (pipeline.kinds.is_farm_stay). A person who has read the place's
own website lists it here, and

    python -m pipeline.confirmed_kinds

writes each listed kind onto its record with the source contributed and the
day it was checked. The OSM sync keeps a contributed kind. An owner's kind wins
over the list, and so does a traveller's kind sent after the check until a
person checks again. A merged place drops out of the list. Validation checks the list
and that every entry has been written (pipeline.validate).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .common import KIND_GROUP, dump_record, load_places, place_path, write_text

CONTRIBUTED = "contributed"
OWNER = "owner"
FEEDBACK = "feedback"


def confirmed_path(root: Path) -> Path:
    return Path(root) / "moderation" / "confirmed_kinds.json"


def load_confirmed(root: Path) -> list[dict]:
    """The entries of the list, in file order. Empty when the file is missing."""
    path = confirmed_path(root)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("places", [])


def confirmed_record(record: dict, entry: dict, now: str) -> dict:
    """The record with the entry's kind as a contribution, or the record itself when nothing changes."""
    sources = record.get("fact_sources", {})
    when = entry["added"] + "T00:00:00Z"
    if record.get("status") == "merged" or sources.get("kind") == OWNER or KIND_GROUP.get(entry["kind"]) != "overnight":
        return record
    # A traveller who changed the kind after the check wins until a person checks again.
    if sources.get("kind") == FEEDBACK and record.get("fact_dates", {}).get("kind", "") > when:
        return record
    if (
        record["kind"] == entry["kind"]
        and sources.get("kind") == CONTRIBUTED
        and record.get("fact_dates", {}).get("kind") == when
    ):
        return record
    changed = dict(record)
    changed["kind"] = entry["kind"]
    changed["group"] = KIND_GROUP[entry["kind"]]
    changed["fact_sources"] = {**sources, "kind": CONTRIBUTED}
    changed["fact_dates"] = {**record.get("fact_dates", {}), "kind": when}
    changed["updated"] = max(now, record["updated"])
    return changed


def apply_confirmed(root: Path, now: str | None = None) -> list[dict]:
    """Write every listed kind onto its record. Returns the records that changed."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    places = load_places(root)
    changed = []
    for entry in load_confirmed(root):
        if entry["added"] > now[:10]:
            continue  # dated after today (UTC): validation refuses it
        record = places.get(entry["id"])
        if record is None:
            continue
        fresh = confirmed_record(record, entry, now)
        if fresh is not record:
            write_text(place_path(root, fresh["id"]), dump_record(fresh))
            places[fresh["id"]] = fresh
            changed.append(fresh)
    return changed


def unapplied(root: Path, places: dict[str, dict]) -> list[str]:
    """Ids on the list whose record does not carry the entry's kind yet."""
    return [
        entry["id"]
        for entry in load_confirmed(root)
        if entry["id"] in places and confirmed_record(places[entry["id"]], entry, "0000") is not places[entry["id"]]
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    for record in apply_confirmed(args.root):
        print(f"{record['id']}: {record['kind']} ({record['name']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
