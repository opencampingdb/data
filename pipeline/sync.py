"""Merge an extract into places/ and write a sync report.

Usage:
    python -m pipeline.sync extract.ndjson --root . \
        --report sync-report.md --summary sync-summary.json

Rules (SPEC, "OSM sync"):
- A record is matched to an OSM object by osm.type + osm.id.
- An OSM object with no record gets a new record and a new id, ocdb_<ULID>.
- OSM-sourced facts, name and location are refreshed. Any of them whose
  fact_sources entry is not "osm" (feedback, contributed, owner or
  community_report) is kept as it is, and keeps its source: a value from
  community reports never becomes an OSM value. The one exception is
  overture, a gap fill: once OSM gives a value for that fact, name or
  location, OSM's value replaces it and its source and date are dropped.
  While OSM gives none, the overture value stays, and so does a value listed
  in overture/taken.json, which a person chose over OSM's. Sync never overwrites a value whose source is owner. A record with no
  fact_sources entry for name or location takes both from OSM.
- A record whose OSM object has gone (deleted, or its tags taken off) follows
  the place when a mapper draws it again as another object, most often a
  point replaced by an outline (find_moves). It keeps its id, so nothing that
  hangs off the id is lost: its osm link moves to the new object, which gets
  no record of its own, and the old object goes into merged_osm, so it never
  becomes a record again if it comes back. The report lists these under
  "Moved to a new OSM object".
- A record whose OSM object has gone with no such object is never deleted.
  When OSM's history shows the place closed (a lifecycle prefix such as
  disused: on its main tag), the record's status becomes "closed" with
  fact_sources.status "osm", and the report lists it under "Closed in OSM".
  Should the object come back into the extract, that record opens again. An
  owner's listing, or a status from another source, is left for a person.
  Every other gone record is listed in the report as "gone from OSM" for a
  person to decide. Records already set to "closed" are no longer listed.
- status, reopens, description, owner_verified and rating never come from
  OSM, so sync leaves them alone, with their fact_sources entries.
- A record without an OSM link (osm is null) is never touched, flagged or
  deleted. Sync does not even read it beyond its id.
- A merged record (a tombstone, status "merged") is never touched or
  revived. An OSM object listed in a record's merged_osm belongs to that
  record: it is never made into a new record, and it does not change the
  record (which follows its own osm link).
- After the merge into places/, likely duplicates are listed in the report
  (pipeline.duplicates), leaving out pairs on the distinct list and pairs
  the rules in pipeline.geometry find to be separate places (with
  --geometry, the sidecar pipeline.extract wrote). Sync never merges them.
- kind is refreshed from the extract, and group follows kind. A kind change
  counts as an update.
- Records still carrying a kind from before the OTWD vocabulary (camp_site,
  toilets and so on) are moved to the new kind even when their OSM object is
  gone, so that every record validates. See LEGACY_KINDS.
- osm.timestamp is the time of the OSM object's current version. An extract
  without timestamps keeps the record's timestamp while the version is the
  same. Adding a timestamp to a record that had none does not move
  "updated", since the place itself did not change.
- fact_dates follows fact_sources: a date is kept for every value that is
  not from OSM. Sync never adds one, because it never adds such a value.
- last_confirmed is kept as it is. Only the feedback engine sets it.
- "updated" moves only when the record's content changes, so running the
  same extract twice changes nothing.
- A new or refreshed record that schema/place.schema.json refuses is not
  written. A new one gets no file, and a refreshed one keeps its file as it
  was. The report lists it under "Skipped" with the reasons, so one OSM value
  costs one record and the rest of the sync goes ahead.
"""

import argparse
import copy
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ulid import ULID

from .common import (
    OVERTURE,
    EXTRA_SOURCE_KEYS,
    KIND_GROUP,
    dump_record,
    load_distinct,
    load_places,
    load_taken,
    place_path,
    utc_now,
    write_text,
)
from .custody import HISTORY_FILE, OsmHistory, Resolution, ref, relink, resolve
from .merge import MergeError, merge
from .duplicates import find_duplicates
from .geometry import Geometry, load_geometry
from .kinds import fee_looks_wrong
from .validate import load_validator

# Lists in the report are cut at this length. When four full lists would
# still pass MAX_REPORT_CHARS (a sync that touches nearly every record),
# render_report cuts them shorter, so the PR body stays under GitHub's 65,536
# character limit.
REPORT_LIST_LIMIT = 200
MAX_REPORT_CHARS = 60000

# The Overture import PR merges itself only below this change percentage.
# The OSM sync PR is judged by pipeline.sync_gate instead.
AUTO_MERGE_BELOW_PERCENT = 2.0

# Kinds used before the OTWD vocabulary, and the kind each one becomes when
# the record is not refreshed from OSM. camp_site is decided by the fee fact.
LEGACY_KINDS = {
    "camp_site": None,
    "caravan_site": "caravan_park",
    "rest_area": "rest_area",
    "dump_station": "dump_point",
    "drinking_water": "drinking_water_point",
    "toilets": "public_toilet",
    "shower": "public_shower",
    "picnic_site": "picnic_site",
}


@dataclass
class SyncResult:
    """What one sync run did."""

    new: list[dict] = field(default_factory=list)
    updated: list[dict] = field(default_factory=list)
    gone: list[dict] = field(default_factory=list)
    # Records closed because OSM marks the place closed, and records opened again because it came back.
    closed: list[dict] = field(default_factory=list)
    reopened: list[dict] = field(default_factory=list)
    # Records that followed their place to another OSM object, each {"record": ..., "from": old osm link, "how": Resolution}.
    moved: list[dict] = field(default_factory=list)
    # What custody.resolve found for every record whose object left the extract.
    custody: list[Resolution] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)
    # Records the place schema refuses, each {"record": ..., "errors": [...]}.
    skipped: list[dict] = field(default_factory=list)
    # Records whose kind OSM changed, each {"record": ..., "from": the kind before}. A person reads them before merging.
    kind_changes: list[dict] = field(default_factory=list)
    # Places to stay whose fee says free while the name says a paid park (pipeline.kinds.fee_looks_wrong).
    fee_doubts: list[dict] = field(default_factory=list)
    unchanged: int = 0
    records_before: int = 0
    records_after: int = 0

    @property
    def change_percent(self) -> float:
        """New, updated, moved and gone records as a percentage of all records after the sync.

        A record that is both updated and gone (an old record migrated to the
        new kinds) counts once.
        """
        changed = len(
            {r["id"] for r in self.new + self.updated + self.gone + self.closed + self.reopened + [m["record"] for m in self.moved]}
        )
        if changed == 0:
            return 0.0
        return round(100.0 * changed / max(self.records_after, 1), 2)


def new_place_id() -> str:
    return f"ocdb_{ULID()}"


def osm_key(osm: dict) -> tuple[str, int]:
    return osm["type"], osm["id"]


def merge_facts(record: dict, osm_facts: dict, taken: dict | None = None) -> tuple[dict, dict]:
    """Combine a record's feedback facts with fresh OSM facts.

    Returns (facts, fact_sources). Facts from feedback or contributions win. An
    overture fact is a gap fill: it stays only while OSM has no value for it,
    unless taken (overture/taken.json, (place id, fact) to value) lists the
    value the record holds, which a person chose over OSM's.
    Every other fact is whatever OSM says now, so a tag removed in OSM removes
    its fact.
    """
    old_facts = record.get("facts", {})
    old_sources = record.get("fact_sources", {})
    taken = taken or {}

    facts, sources = {}, {}
    for key, source in old_sources.items():
        if key in EXTRA_SOURCE_KEYS:
            continue  # name and location are handled in refreshed_record
        if (
            source == OVERTURE
            and key in osm_facts
            and taken.get((record.get("id"), key), Ellipsis) != old_facts.get(key)
        ):
            continue  # OSM now gives a value, which replaces the gap fill
        if source != "osm" and key in old_facts:
            facts[key] = old_facts[key]
            sources[key] = source
    for key, value in osm_facts.items():
        if key not in sources:
            facts[key] = value
            sources[key] = "osm"
    # OSM's dog months belong to OSM's seasonal pets. When another source set
    # pets to something else, the months no longer apply.
    if facts.get("pets") != "seasonal" and sources.get("pets_months") == "osm":
        del facts["pets_months"], sources["pets_months"]
    return facts, sources


def migrated_kind(record: dict) -> str:
    """The new kind for a record that still has a kind from before the OTWD vocabulary."""
    kind = LEGACY_KINDS[record["kind"]]
    if kind is not None:
        return kind
    fee = record.get("facts", {}).get("fee")
    if fee is False:
        return "free_camp"
    if fee is True:
        return "paid_campground"
    return "campground"


def migrated_record(record: dict, now: str) -> dict:
    """The record moved to the new kinds, with its group. Unchanged if already current."""
    fresh = copy.deepcopy(record)
    if fresh["kind"] in LEGACY_KINDS and fresh["kind"] not in KIND_GROUP:
        fresh["kind"] = migrated_kind(fresh)
    fresh["group"] = KIND_GROUP[fresh["kind"]]
    if fresh != record:
        fresh["updated"] = now
    return fresh


def new_record(place: dict, now: str, make_id) -> dict:
    """A brand new record for an OSM object we have not seen before.

    Every value is from OSM, so it has no fact_dates.
    """
    return {
        "id": make_id(),
        "name": place["name"],
        "kind": place["kind"],
        "group": KIND_GROUP[place["kind"]],
        "location": place["location"],
        "osm": place["osm"],
        "facts": dict(place["facts"]),
        "status": "open",
        "rating": None,
        "fact_sources": {key: "osm" for key in place["facts"]},
        "updated": now,
    }


def without_osm_timestamp(record: dict) -> dict:
    """The record without osm.timestamp, to tell a timestamp backfill from a change."""
    if not record.get("osm") or "timestamp" not in record["osm"]:
        return record
    bare = dict(record, osm=dict(record["osm"]))
    del bare["osm"]["timestamp"]
    return bare


def refreshed_osm(old: dict | None, new: dict) -> dict:
    """The extract's osm link, keeping the old timestamp if the extract has none for this version."""
    fresh = dict(new)
    if (
        "timestamp" not in fresh
        and old
        and "timestamp" in old
        and old.get("version") == fresh["version"]
    ):
        fresh["timestamp"] = old["timestamp"]
    return fresh


def refreshed_record(record: dict, place: dict, now: str, taken: dict | None = None) -> dict:
    """The record with OSM data refreshed. "updated" moves only if something changed.

    A timestamp added to an osm link that had none is not a change to the
    place, so it alone does not move "updated".
    """
    fresh = copy.deepcopy(record)
    old_sources = record.get("fact_sources", {})
    # A kind set by feedback, a contribution or the owner wins over OSM's.
    if old_sources.get("kind", "osm") == "osm":
        fresh["kind"] = place["kind"]
        fresh["group"] = KIND_GROUP[place["kind"]]
    fresh["osm"] = refreshed_osm(record.get("osm"), place["osm"])
    fresh["facts"], fresh["fact_sources"] = merge_facts(record, place["facts"], taken)
    # Source entries for name, location, kind and status are carried over as
    # they were. name, location and kind follow OSM unless their source is
    # something else (feedback, contributed, owner, community_report or overture). status
    # never comes from OSM.
    for key in EXTRA_SOURCE_KEYS:
        if key in old_sources:
            fresh["fact_sources"][key] = old_sources[key]
    # An Overture name or location is a gap fill: once OSM gives one, OSM's
    # replaces it and the entry goes, so the key follows OSM again.
    for key in ("name", "location"):
        if old_sources.get(key) == OVERTURE and place[key] is not None:
            del fresh["fact_sources"][key]
    for key in ("name", "location"):
        if fresh["fact_sources"].get(key, "osm") == "osm":
            fresh[key] = place[key]
    dates = {
        key: when
        for key, when in record.get("fact_dates", {}).items()
        if fresh["fact_sources"].get(key, "osm") != "osm"
    }
    fresh.pop("fact_dates", None)
    if dates:
        fresh["fact_dates"] = dates
    if without_osm_timestamp(fresh) != without_osm_timestamp(record):
        fresh["updated"] = now
    return fresh


# Words for the schema rules a refused record breaks. The report names the
# field and the rule, never the value, since the value is OSM text.
SCHEMA_RULE_WORDS = {
    "maxLength": "too long",
    "minLength": "too short",
    "pattern": "not in the form the schema allows",
    "enum": "not one of the allowed values",
    "type": "of the wrong type",
    "additionalProperties": "has a field the schema does not allow",
    "required": "is missing a required field",
}


def schema_reasons(validator, record: dict) -> list[str]:
    """Why the place schema refuses record, one line per error, empty when it passes."""
    reasons = set()
    for error in validator.iter_errors(record):
        path = "/".join(str(p) for p in error.absolute_path) or "(top level)"
        reasons.add(f"{path} {SCHEMA_RULE_WORDS.get(error.validator, 'refused by the schema')}")
    return sorted(reasons)


def sync(
    root: Path,
    extract: list[dict],
    now: str | None = None,
    make_id=new_place_id,
    geometry: Geometry | None = None,
    history: OsmHistory | None = None,
) -> SyncResult:
    """Merge extract records into root/places. Returns what changed.

    history, when given, is OSM's history, which custody.resolve reads for
    records whose object left the extract. Without it, only a record's own
    merged_osm links and the nearby rule can resolve them.
    """
    now = now or utc_now()
    places = load_places(root)
    taken = load_taken(root)
    result = SyncResult(records_before=len(places))
    validator = load_validator("place.schema.json")

    # Records whose object left the extract follow their place where OSM shows where it went.
    # Each is checked against the schema before anything is merged or written.
    result.custody = resolve(places, extract, geometry, history, now)
    in_extract = {osm_key(p["osm"]): p for p in extract}
    handled, moved_ids, stopped = set(), set(), set()
    # Plain moves first, so a merge below finds the record it merges with already following its new object.
    for res in sorted((r for r in result.custody if r.follows), key=lambda r: r.merges):
        place = in_extract[res.new]
        if res.merges and res.merged_id in stopped:
            # The record it would merge with could not follow the object this run: a person looks.
            res.outcome, res.new, res.merged_id = "unclear", None, None
            continue
        keep, drop = res.record_id, res.merged_id
        if res.merges and drop < keep:
            keep, drop = drop, keep  # the older id stays: it is the one most likely to carry what travellers sent
        old_kind = places[keep]["kind"]
        if keep == res.record_id:
            candidate = refreshed_record(relink(places[keep], res.new), place, now, taken)
        elif keep in moved_ids:
            candidate = places[keep]  # it followed the object above, refreshed and checked
        else:
            candidate = refreshed_record(places[keep], place, now, taken)
        errors = schema_reasons(validator, candidate)
        if not errors and res.merges:
            try:
                merge(root, keep, drop, now=now, places=places)
            except MergeError:
                res.outcome, res.new, res.merged_id = "unclear", None, None
                continue
            if keep == res.record_id:
                candidate = refreshed_record(relink(places[keep], res.new), place, now, taken)
                errors = schema_reasons(validator, candidate)
            else:
                candidate = places[keep]
        if errors:
            result.skipped.append({"record": candidate, "errors": errors})
            res.outcome = "refused"
            stopped.add(res.record_id)
            # Nor does the object get a record of its own: the place would then have two.
            handled.add(res.new)
            continue
        if res.merges and drop in moved_ids:
            # The dropped record followed the object above. It is a tombstone now, so it leaves the moved list.
            result.moved = [m for m in result.moved if m["id"] != drop]
            moved_ids.discard(drop)
        res.kept_id = keep
        if keep == res.record_id:
            candidate["updated"] = now
            places[keep] = candidate
            write_text(place_path(root, keep), dump_record(candidate))
        res.merged_id = drop if res.merges else None
        if keep == res.record_id and candidate["kind"] != old_kind:  # a kept older record is reported by the loop below
            result.kind_changes.append({"record": candidate, "from": old_kind})
        result.moved.append({"id": res.record_id, "record": candidate, "from": {"type": res.old[0], "id": res.old[1]}, "how": res})
        if keep == res.record_id:
            handled.add(res.new)  # written above; a kept older record is refreshed by the loop below
        moved_ids.add(res.record_id)

    live = [r for r in places.values() if r.get("status") != "merged"]
    by_osm = {osm_key(r["osm"]): r for r in live if r.get("osm")}
    merged_osm = {
        (m["type"], m["id"]): r["id"] for r in live for m in r.get("merged_osm", [])
    }
    seen = {osm_key(place["osm"]) for place in extract}

    for place in extract:
        key = osm_key(place["osm"])
        if key in handled:
            continue  # a record followed its place here, above
        if key in merged_osm and key not in by_osm:
            continue  # merged into another record by a person
        existing = by_osm.get(key)
        reopens = False
        if existing is None:
            record = new_record(place, now, make_id)
        else:
            record = refreshed_record(existing, place, now, taken)
            reopens = record.get("status") == "closed" and record.get("fact_sources", {}).get("status") == "osm"
            if reopens:
                # The sync closed it because OSM did; OSM maps it as a place again.
                record["status"] = "open"
                record["fact_sources"] = {k: v for k, v in record["fact_sources"].items() if k != "status"}
                record["updated"] = now
            if record == existing:
                result.unchanged += 1
                continue
        errors = schema_reasons(validator, record)
        if errors:
            result.skipped.append({"record": record, "errors": errors})
            continue
        if existing is not None and record["kind"] != existing["kind"]:
            result.kind_changes.append({"record": record, "from": existing["kind"]})
        if existing is not None and reopens:
            result.reopened.append(record)
        else:
            (result.new if existing is None else result.updated).append(record)
        write_text(place_path(root, record["id"]), dump_record(record))

    # Records gone from OSM keep everything except an old kind, which moves
    # to the new vocabulary. Records without an OSM link are left alone.
    updated_ids = {r["id"] for r in result.updated}
    said = {r.record_id: r for r in result.custody}
    for record in sorted(live, key=lambda r: r["id"]):
        osm = record.get("osm")
        if not osm or osm_key(osm) in seen or record["id"] in moved_ids:
            continue
        current = migrated_record(record, now)
        res = said.get(current["id"])
        if res is not None and res.closes and current.get("status") == "open" and closable(current):
            current = {**current, "status": "closed", "fact_sources": {**current.get("fact_sources", {}), "status": "osm"}, "updated": now}
            if not schema_reasons(validator, current):
                write_text(place_path(root, current["id"]), dump_record(current))
                result.closed.append(current)
                continue
            current = migrated_record(record, now)
        if current != record and current["id"] not in updated_ids:
            write_text(place_path(root, current["id"]), dump_record(current))
            result.updated.append(current)
        if current.get("status") != "closed":
            result.gone.append(current)
    result.gone.sort(key=lambda r: osm_key(r["osm"]))
    result.moved.sort(key=lambda m: osm_key(m["from"]))
    if history is not None:
        history.save({ref(r.old) for r in result.custody if r.record_id not in moved_ids})

    result.records_after = result.records_before + len(result.new)
    after = list(load_places(root).values())
    result.duplicates = find_duplicates(after, load_distinct(root), geometry)
    result.fee_doubts = sorted(
        (r for r in after if r.get("status") != "merged" and fee_looks_wrong(r)), key=lambda r: r["id"]
    )
    return result


def closable(record: dict) -> bool:
    """Whether the sync may close record: never an owner's listing, nor a status another source set."""
    return not record.get("owner_verified") and "status" not in record.get("fact_sources", {}) and "owner" not in record.get(
        "fact_sources", {}
    ).values()


def escape_cell(text: str | None) -> str:
    """Make OSM text safe to show in a Markdown table cell in a PR body.

    Pipes would break the table, backticks the code span, an @ could
    notify a GitHub user and square brackets could make a link, so all four
    are neutralised.
    """
    if text is None:
        return "(unnamed)"
    text = text.replace("\\", "\\\\").replace("|", "\\|").replace("`", "'")
    text = text.replace("[", "\\[").replace("]", "\\]")
    text = text.replace("@", "(at)")
    return text.replace("\n", " ").replace("\r", " ")


def osm_link(osm: dict | None) -> str:
    if not osm:
        return "(not from OSM)"
    ref = f"{osm['type']}/{osm['id']}"
    return f"[{ref}](https://www.openstreetmap.org/{ref})"


def table(records: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    lines = ["| Record | Kind | Name | OSM object |", "|---|---|---|---|"]
    for record in records[:limit]:
        lines.append(
            f"| `{record['id']}` | {record['kind']} | {escape_cell(record['name'])} "
            f"| {osm_link(record.get('osm'))} |"
        )
    if len(records) > limit:
        lines.append("")
        lines.append(f"And {len(records) - limit} more, not listed here.")
    return lines


def kind_changes_table(changes: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    """Records whose kind this sync changed, with the kind before and after."""
    lines = ["| Record | Name | Was | Now | OSM object |", "|---|---|---|---|---|"]
    for change in changes[:limit]:
        record = change["record"]
        lines.append(
            f"| `{record['id']}` | {escape_cell(record['name'])} | {change['from']} | {record['kind']} "
            f"| {osm_link(record.get('osm'))} |"
        )
    if len(changes) > limit:
        lines.append("")
        lines.append(f"And {len(changes) - limit} more, not listed here.")
    return lines


def fee_doubts_table(records: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    """Places to stay that say free from a source other than OSM while their name says a paid park."""
    lines = [
        "A person checks each one against the park's own website and removes a free fee that is not this park's.",
        "",
        "| Record | Kind | Name | Fee source | OSM object |",
        "|---|---|---|---|---|",
    ]
    for record in records[:limit]:
        lines.append(
            f"| `{record['id']}` | {record['kind']} | {escape_cell(record['name'])} "
            f"| {record['fact_sources'].get('fee')} | {osm_link(record.get('osm'))} |"
        )
    if len(records) > limit:
        lines.append("")
        lines.append(f"And {len(records) - limit} more, not listed here.")
    return lines


HOW_MOVED = {
    "own": "already merged into this record",
    "history": "took over in {changeset}",
    "merged": "took over in {changeset}; `{dropped}` merged into `{kept}`, the older record",
    "nearby": "the same name, drawn again nearby",
    "same_place": "removed in {changeset}, and mapped by another record nearby; `{dropped}` merged into `{kept}`, the older record",
}

WHAT_OSM_SAYS = {
    "closed_in_osm": "closed in OSM ({tags}) in {changeset}",
    "retagged": "now tagged {tags} in {changeset}",
    "deleted": "removed in {changeset}, with nothing in its place",
    "unclear": "more than one record or object could be it, or it has an owner",
    "refused": "could follow another object, but the place schema refuses the record",
    "not_looked_up": "history not read",
}


def changeset_link(changeset: int | None) -> str:
    return f"[changeset {changeset}](https://www.openstreetmap.org/changeset/{changeset})" if changeset else "an unknown changeset"


def custody_words(res, table: dict) -> str:
    tags = ", ".join(f"{escape_cell(k)}={escape_cell(v)}" for k, v in sorted((res.tags or {}).items()))
    kept = res.kept_id or res.record_id
    return table[res.outcome].format(
        changeset=changeset_link(res.changeset), dropped=res.merged_id, kept=kept, tags=tags or "no tags"
    )


def moved_table(moved: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    lines = ["| Record | Kind | Name | Was | Now | How |", "|---|---|---|---|---|---|"]
    for move in moved[:limit]:
        record = move["record"]
        lines.append(
            f"| `{move.get('id', record['id'])}` | {record['kind']} | {escape_cell(record['name'])} "
            f"| {osm_link(move['from'])} | {osm_link(record.get('osm'))} | {custody_words(move['how'], HOW_MOVED)} |"
        )
    if len(moved) > limit:
        lines.append("")
        lines.append(f"And {len(moved) - limit} more, not listed here.")
    return lines


def gone_table(gone: list[dict], custody: list, limit: int = REPORT_LIST_LIMIT) -> list[str]:
    said = {r.record_id: r for r in custody}
    lines = ["| Record | Kind | Name | OSM object | What OSM says |", "|---|---|---|---|---|"]
    for record in gone[:limit]:
        res = said.get(record["id"])
        lines.append(
            f"| `{record['id']}` | {record['kind']} | {escape_cell(record['name'])} "
            f"| {osm_link(record.get('osm'))} | {custody_words(res, WHAT_OSM_SAYS) if res else 'history not read'} |"
        )
    if len(gone) > limit:
        lines.append("")
        lines.append(f"And {len(gone) - limit} more, not listed here.")
    return lines


def skipped_table(skipped: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    lines = [
        "The place schema refuses these OSM objects as extracted, so their records "
        "were not written. A record that already existed is left as it was. Fix the "
        "value in OSM or the extract.",
        "",
        "| OSM object | Name | Reasons |",
        "|---|---|---|",
    ]
    for item in skipped[:limit]:
        record = item["record"]
        reasons = "; ".join(item["errors"])
        if len(reasons) > 300:
            reasons = reasons[:300] + "..."
        lines.append(f"| {osm_link(record.get('osm'))} | {escape_cell(record['name'])} | {escape_cell(reasons)} |")
    if len(skipped) > limit:
        lines.append("")
        lines.append(f"And {len(skipped) - limit} more, not listed here.")
    return lines


def duplicates_table(pairs: list[dict], limit: int = REPORT_LIST_LIMIT) -> list[str]:
    lines = [
        "Pairs that are likely the same place. Nothing was merged. To merge, keep one "
        "and run `python -m pipeline.merge <keep_id> <drop_id>` in a separate PR.",
        "",
        "| Record A | Name A | Kind A | Record B | Name B | Kind B | Distance |",
        "|---|---|---|---|---|---|---:|",
    ]
    for pair in pairs[:limit]:
        a, b = pair["a"], pair["b"]
        lines.append(
            f"| `{a['id']}` | {escape_cell(a['name'])} | {a['kind']} "
            f"| `{b['id']}` | {escape_cell(b['name'])} | {b['kind']} | {pair['distance_m']:.0f} m |"
        )
    if len(pairs) > limit:
        lines.append("")
        lines.append(f"And {len(pairs) - limit} more, not listed here.")
    return lines


def render_report(result: SyncResult, source: str | None = None) -> str:
    """The sync report as Markdown, used as the PR body, at most MAX_REPORT_CHARS long.

    Lists are cut at REPORT_LIST_LIMIT rows, and shorter when the report
    would still be too long: first the possible duplicates, new and updated
    lists, then the lists a person acts on (moved, gone, skipped and
    kinds changed).
    """
    for keep in (REPORT_LIST_LIMIT, REPORT_LIST_LIMIT // 2, REPORT_LIST_LIMIT // 4, 0):
        limit = REPORT_LIST_LIMIT
        while True:
            report = _render_report(result, source, limit, keep)
            if len(report) <= MAX_REPORT_CHARS:
                return report
            if limit == 0:
                break
            limit //= 2
    return report


def _render_report(result: SyncResult, source: str | None, limit: int, keep: int | None = None) -> str:
    """The report with the duplicates, new and updated lists cut at limit, and the moved, gone and skipped lists at keep."""
    keep = limit if keep is None else keep
    lines = ["# OSM sync report", ""]
    if source:
        lines += [f"Source: {escape_cell(source)}", ""]
    lines += [
        "| | Records |",
        "|---|---:|",
        f"| Before | {result.records_before} |",
        f"| New | {len(result.new)} |",
        f"| Updated | {len(result.updated)} |",
        f"| Unchanged | {result.unchanged} |",
        f"| Moved to a new OSM object | {len(result.moved)} |",
        f"| Closed in OSM | {len(result.closed)} |",
        f"| Opened again | {len(result.reopened)} |",
        f"| Gone from OSM | {len(result.gone)} |",
        f"| Skipped | {len(result.skipped)} |",
        f"| After | {result.records_after} |",
        "",
        f"Change: {result.change_percent:.2f}% of records "
        f"(new, updated, moved, closed, opened again and gone, out of all records after the sync).",
        "",
        "Whether the PR merges itself is decided by the merge checks at the end of this report.",
        "",
        "## Moved to a new OSM object",
        "",
    ]
    if result.moved:
        lines += [
            "OSM shows these places mapped as another object now: a mapper merged a point into an outline, "
            "redrew the place or fixed a place mapped twice. Each record keeps its id and follows the new object, "
            "and the old one is kept in `merged_osm`. To undo one, set `osm` back and take the old object out of `merged_osm`.",
            "",
            *moved_table(result.moved, keep),
        ]
    else:
        lines.append("None.")
    lines += ["", "## Closed in OSM", ""]
    if result.closed or result.reopened:
        lines += [
            "OSM marks these places closed, so their status is now `closed`. Records under \"Opened again\" were closed "
            "this way before and OSM maps them as places again. To keep one open, set `status` back and remove "
            "`fact_sources.status`, then fix OSM.",
            "",
            *gone_table(result.closed, result.custody, keep),
        ]
        if result.reopened:
            lines += ["", "Opened again:", "", *table(result.reopened, keep)]
    else:
        lines.append("None.")
    lines += [
        "",
        "## Gone from OSM",
        "",
    ]
    if result.gone:
        lines += [
            "These records are kept. A person decides for each one: set `status` to "
            "`closed`, fix it in OSM, or remove the file in a separate PR. The last column is what "
            "OSM's history says happened to the object.",
            "",
            *gone_table(result.gone, result.custody, keep),
        ]
    else:
        lines.append("None.")
    lines += ["", "## Skipped", ""]
    lines += skipped_table(result.skipped, keep) if result.skipped else ["None."]
    lines += ["", "## Kinds changed", ""]
    lines += kind_changes_table(result.kind_changes, keep) if result.kind_changes else ["None."]
    lines += ["", "## Fees that look wrong", ""]
    lines += fee_doubts_table(result.fee_doubts, keep) if result.fee_doubts else ["None."]
    lines += ["", "## Possible duplicates", ""]
    lines += duplicates_table(result.duplicates, limit) if result.duplicates else ["None."]
    lines += ["", "## New", ""]
    lines += table(result.new, limit) if result.new else ["None."]
    lines += ["", "## Updated", ""]
    lines += table(result.updated, limit) if result.updated else ["None."]
    return "\n".join(lines) + "\n"


def load_extract(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("extract", type=Path, help="NDJSON written by pipeline.extract")
    parser.add_argument("--root", type=Path, default=Path("."), help="data repository root")
    parser.add_argument("--report", type=Path, default=Path("sync-report.md"))
    parser.add_argument("--summary", type=Path, help="also write counts as JSON here")
    parser.add_argument("--source", help="describes the OSM file, shown in the report")
    parser.add_argument("--geometry", type=Path, help="geometry sidecar written by pipeline.extract --geometry, for the duplicate rules")
    parser.add_argument(
        "--osm-history",
        action="store_true",
        help=f"read OSM's history for records whose object left the extract, kept in {HISTORY_FILE}",
    )
    args = parser.parse_args(argv)

    history = OsmHistory(args.root / HISTORY_FILE) if args.osm_history else None
    result = sync(args.root, load_extract(args.extract), geometry=load_geometry(args.geometry), history=history)
    if history is not None:
        print(f"OSM history: {history.looked_up} looked up, {history.failed} could not be read", file=sys.stderr)
    write_text(args.report, render_report(result, args.source))

    summary = {
        "new": len(result.new),
        "updated": len(result.updated),
        "moved": len(result.moved),
        "gone": len(result.gone),
        "closed": len(result.closed),
        "reopened": len(result.reopened),
        "skipped": len(result.skipped),
        "unchanged": result.unchanged,
        "records_before": result.records_before,
        "records_after": result.records_after,
        "change_percent": result.change_percent,
        "possible_duplicates": len(result.duplicates),
    }
    if args.summary:
        write_text(args.summary, json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, sort_keys=True), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
