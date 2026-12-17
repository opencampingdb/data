"""Check every place and review file in the repository.

Usage:
    python -m pipeline.validate --root .
    python -m pipeline.validate --root . --release-dir dist

Exits 0 when everything is valid. Otherwise prints one line per problem and
exits 1. Checks:
- every place file against schema/place.schema.json and every review line
  against schema/review.schema.json (no key outside the schema is allowed)
- place files are in canonical form (sorted keys, 2-space indent, trailing
  newline) and sit at places/<last 2 characters of id, lower case>/<id>.json
- kind is one of schema/kinds.json and group is that kind's group
- coordinates have at most 6 decimal places
- fact_sources has every key of facts and no other fact, plus optional
  name, location and status entries. Sources are osm, feedback,
  contributed, owner, community_report and overture. The source rule and fact_rules
  appear only in released records (pipeline.release), never in places/,
  and so does label (pipeline.labels)
- the nearby facts nearest_beach, nearest_boat_ramp, nearest_major_road,
  entrances, locality, lga, protected_area, nearest_waterway and nearest_feature have
  the source osm: no fact report sets them
- fact_dates has a date for exactly the fact_sources entries whose source is
  not osm, none of them later than updated
- with --release-dir, every released record in places.ndjson.gz against
  schema/place.schema.json, and its fact_dates: the dates the files hold,
  plus osm.timestamp for each fact_sources entry that is osm when the record
  has one (pipeline.common.with_osm_dates)
- last_confirmed is not in the future. It may be later than updated, which
  a confirmation does not move
- standing and moderator are only on a place with osm null (a place a
  traveller added, or an Overture candidate)
- no two records share an id or an OSM object (merged_osm included,
  tombstones left out)
- a tombstone (status merged) has merged_into, naming a record that is not
  itself merged, and has no reviews. No other record has merged_into
- review lines are compact JSON with sorted keys, sorted by id
- reviews belong to a place that exists, have unique ids, and the place's
  rating has the right count and the mean rounded to 1 decimal place, half up,
  counting only visible reviews (not hidden, not from a blocked contributor)
- there is no fees/ folder: fee reports (what a traveller paid) are no
  longer collected, and the charge facts hold what a place publishes
- moderation/blocked_contributors.json matches its schema, sorted by
  contributor, each contributor once. moderation/ holds only that file,
  distinct_places.json, removed_reviews.json and the files in
  MODERATION_FILES
- moderation/removed_reviews.json matches its schema, sorted by review, each
  review once, and no review line in reviews/ has a listed id: a review a
  person removed is never added again
- moderation/commons-do-not-match.json matches its schema, sorted by place
  then file, each pair once, naming places that exist
- localities/localities.ndjson matches its schema, canonical and sorted by
  osm_id, each locality once
- moderation/distinct_places.json matches its schema, each pair once with a
  before b, sorted, naming places that exist
- moderation/confirmed_kinds.json matches its schema, sorted by id, each place
  once, naming places to stay that exist with kinds of places to stay, dated
  no later than today, and every entry written to its record
- pets_months only goes with pets seasonal
- values with the source owner need owner_verified true. A farm_stay its
  owner lists (osm null, kind or name from the owner) has entry private,
  booking_required true, and a booking_url or a phone. A description is checked like review text. reopens is a real date
  and only goes with status temporarily_closed
- review text has no email addresses, phone numbers, links, social media
  handles or obvious personal names ("my name is", sign-offs like "Cheers, Sam")
"""

import argparse
import gzip
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator

from .common import (
    EXTRA_SOURCE_KEYS,
    KIND_GROUP,
    OSM_ONLY_FACTS,
    GNAF,
    RULE,
    pets_months_ok,
    dump_line,
    dump_record,
    iter_place_files,
    blocked_path,
    distinct_path,
    is_visible,
    iter_review_files,
    load_blocked,
    load_removed,
    place_path,
    removed_path,
    rating_mean,
    utc_now,
)
from .confirmed_kinds import confirmed_path, unapplied
from .localities import LOCALITIES_FILE

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"

# Files a pipeline step writes in moderation/ besides the two lists above.
MODERATION_FILES = (
    "opposite-side-splits.csv",  # pipeline.split
    "heavy-vehicle-candidates.csv",  # pipeline.vehicle_access
    "automatic-merges.csv",  # pipeline.merge --auto
    "commons-do-not-match.json",  # read by pipeline.commons
    "confirmed_kinds.json",  # pipeline.confirmed_kinds
)

# ISO dates (2026-10-30 or 2026-10, with an optional time after a T). They are
# blanked out before the checks below, so that a date, or several dates in a
# row, is never read as a phone number. The feedback engine's moderation
# applies the same rule, so the two agree.
ISO_DATE = re.compile(r"(?<!\d)\d{4}-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?(?!\d)")

# Personal details that must never appear in review text. Each pattern is
# paired with the reason shown in the error.
TEXT_RULES = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "an email address"),
    # Eight or more digits with only spaces, dots, dashes or brackets between them.
    (re.compile(r"(?<![\w])\+?\d(?:[\s().-]{0,2}\d){7,}"), "a phone number"),
    (
        re.compile(r"(?i)https?://|\bwww\.|\b[a-z0-9-]+\.(?:com|net|org|au|io|me)\b"),
        "a link",
    ),
    (re.compile(r"(?<![\w.])@[A-Za-z0-9_]{2,}"), "a social media handle"),
    (re.compile(r"(?i)\bmy name(?:'s| is)\b"), "a personal name"),
    (re.compile(r"(?i)\b(?:call|text|ring|contact|email|message|dm) me\b"), "a request for contact"),
    # A sign-off with a capitalised first name at the very end: "Cheers, Sam".
    (
        re.compile(r"(?:^|[.!?\n]\s*)(?i:cheers|regards|thanks|thank you|love|from)[,!\s-]+[A-Z][a-z]+[.!]?\s*$"),
        "a personal name",
    ),
]


def load_validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def schema_errors(validator: Draft202012Validator, obj, where: str) -> list[str]:
    errors = []
    for error in sorted(validator.iter_errors(obj), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in error.absolute_path) or "(top level)"
        errors.append(f"{where}: {path}: {error.message}")
    return errors


def text_problems(text: str) -> list[str]:
    """Reasons a review text must be refused, empty when it is fine."""
    without_dates = ISO_DATE.sub(" ", text)
    return [reason for pattern, reason in TEXT_RULES if pattern.search(without_dates)]


def has_at_most_places(value: float, places: int = 6) -> bool:
    return round(value, places) == value


def check_place_file(root: Path, path: Path, validator, now: str) -> tuple[dict | None, list[str]]:
    """Validate one place file. Returns the record (if it parsed) and the errors.

    now is the time of the check, ISO 8601 UTC.
    """
    where = str(path.relative_to(root)).replace("\\", "/")
    try:
        text = path.read_bytes().decode("utf-8")
        record = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [f"{where}: not valid UTF-8 JSON: {exc}"]

    errors = schema_errors(validator, record, where)
    if not isinstance(record, dict) or errors:
        return (record if isinstance(record, dict) else None), errors

    if text != dump_record(record):
        errors.append(
            f"{where}: not in canonical form (sorted keys, 2-space indent, "
            "UTF-8 characters as they are, LF line endings, one trailing newline)"
        )

    expected = place_path(root, record["id"])
    if path.resolve() != expected.resolve():
        errors.append(f"{where}: should be at {expected.relative_to(root).as_posix()}")

    if record["group"] != KIND_GROUP[record["kind"]]:
        errors.append(
            f"{where}: group {record['group']} does not match kind {record['kind']}, "
            f"which is in group {KIND_GROUP[record['kind']]}"
        )

    for axis in ("lat", "lon"):
        if not has_at_most_places(record["location"][axis]):
            errors.append(f"{where}: location/{axis} has more than 6 decimal places")

    source_keys = set(record["fact_sources"]) - set(EXTRA_SOURCE_KEYS)
    if set(record["facts"]) != source_keys:
        differ = sorted(set(record["facts"]) ^ source_keys)
        errors.append(
            f"{where}: fact_sources must have an entry for every fact and no other fact, "
            f"differ on {differ}"
        )

    errors += fact_date_errors(record, where)
    reported = sorted(
        k for k in OSM_ONLY_FACTS if k in record["fact_sources"] and record["fact_sources"][k] != "osm"
    )
    if reported:
        errors.append(f"{where}: {reported} come from OSM only, so their source must be osm")
    if "pets_months" in record["facts"]:
        if record["facts"].get("pets") != "seasonal":
            errors.append(f"{where}: pets_months is only for a place whose pets fact is seasonal")
        if not pets_months_ok(record["facts"]["pets_months"]):
            errors.append(f"{where}: pets_months must be two different months, such as May-Sep")
    ruled = sorted(k for k, source in record["fact_sources"].items() if source == RULE)
    if ruled or "fact_rules" in record:
        errors.append(
            f"{where}: rule facts and fact_rules are set by the release from schema/fact_rules.json, "
            f"never stored in places/ (found {ruled or ['fact_rules']})"
        )
    address = record["facts"].get("address")
    if address and not address.get("street") and not address.get("place"):
        errors.append(f"{where}: an address in places/ has a street or a place; only a released address may hold a suburb alone")
    if GNAF in record["fact_sources"].values():
        errors.append(f"{where}: gnaf addresses are completed by the release (pipeline.addresses), never stored in places/")
    if "label" in record:
        errors.append(f"{where}: label is built by the release (pipeline.labels), never stored in places/")
    if record.get("last_confirmed", "") > now:
        errors.append(f"{where}: last_confirmed {record['last_confirmed']} is in the future")
    if "standing" in record and record["osm"] is not None:
        errors.append(f"{where}: standing is only for a place a traveller added, which has osm null")
    if "moderator" in record and record["osm"] is not None:
        errors.append(f"{where}: moderator is only for a place a traveller added, which has osm null")
    errors += owner_errors(record, where)
    return record, errors


def fact_date_errors(record: dict, where: str) -> list[str]:
    """fact_dates dates every value that did not come from OSM, and nothing else."""
    dates = record.get("fact_dates", {})
    not_osm = {k for k, source in record["fact_sources"].items() if source not in ("osm", RULE, GNAF)}
    errors = []
    if set(dates) != not_osm:
        differ = sorted(set(dates) ^ not_osm)
        errors.append(
            f"{where}: fact_dates must have an entry for every fact_sources entry that is "
            f"not osm and no other, differ on {differ}"
        )
    later = sorted(k for k, when in dates.items() if when > record["updated"])
    if later:
        errors.append(f"{where}: fact_dates later than updated for {later}")
    return errors


def released_fact_date_errors(record: dict, where: str) -> list[str]:
    """A released record dates every value not from OSM, a rule or G-NAF, and each OSM value with osm.timestamp."""
    dates = record.get("fact_dates", {})
    sources = record["fact_sources"]
    stamp = (record.get("osm") or {}).get("timestamp")
    dated = {k for k, source in sources.items() if source not in (RULE, GNAF) and (source != "osm" or stamp is not None)}
    errors = []
    if set(dates) != dated:
        differ = sorted(set(dates) ^ dated)
        errors.append(
            f"{where}: fact_dates must have an entry for every fact_sources entry that is "
            f"not rule, and for osm only when osm.timestamp is set, differ on {differ}"
        )
    wrong = sorted(k for k, when in dates.items() if sources.get(k) == "osm" and stamp is not None and when != stamp)
    if wrong:
        errors.append(f"{where}: fact_dates of an osm value must be osm.timestamp, differ on {wrong}")
    return errors


def validate_release(release_dir: Path) -> list[str]:
    """Every problem found in the released places file, as readable lines. Empty means valid."""
    validator = load_validator("place.schema.json")
    errors = []
    path = Path(release_dir) / "places.ndjson.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            where = f"{path.name} line {number} ({record.get('id')})"
            found = schema_errors(validator, record, where)
            errors += found or released_fact_date_errors(record, where)
    return errors


def owner_errors(record: dict, where: str) -> list[str]:
    """Rules for owner values, farm stays, descriptions and temporary closures."""
    errors = []
    facts = record["facts"]

    # Values from an owner need an owner a person has approved.
    owned = sorted(k for k, source in record["fact_sources"].items() if source == "owner")
    if owned and record.get("owner_verified") is not True:
        errors.append(f"{where}: {owned} have the source owner, so owner_verified must be true")

    # A farm stay its owner lists (osm null, its kind or name from the owner)
    # is private land booked before arriving. One from OSM, Overture or a
    # contributor keeps whatever its source says about entry and booking, also
    # after its owner claims it.
    owner_listed = "owner" in (record["fact_sources"].get("kind"), record["fact_sources"].get("name"))
    if record["kind"] == "farm_stay" and record["osm"] is None and owner_listed:
        if facts.get("entry") != "private":
            errors.append(f"{where}: a farm_stay must have the fact entry private")
        if facts.get("booking_required") is not True:
            errors.append(f"{where}: a farm_stay must have the fact booking_required true")
        if "booking_url" not in facts and "phone" not in facts:
            errors.append(f"{where}: a farm_stay needs a booking_url or a phone fact")

    # The description is published, so it is checked like review text.
    if "description" in record:
        for reason in text_problems(record["description"]):
            errors.append(f"{where}: description contains {reason}")

    # reopens goes with a temporary closure, and is a real date.
    if "reopens" in record:
        if record["status"] != "temporarily_closed":
            errors.append(f"{where}: reopens is set but status is not temporarily_closed")
        try:
            date.fromisoformat(record["reopens"])
        except ValueError:
            errors.append(f"{where}: reopens {record['reopens']} is not a real date")
    return errors


def check_places(root: Path, now: str) -> tuple[dict[str, dict], list[str]]:
    validator = load_validator("place.schema.json")
    errors: list[str] = []
    places: dict[str, dict] = {}
    osm_owner: dict[tuple, str] = {}

    for path in sorted((root / "places").rglob("*")):
        if path.is_file() and path.suffix != ".json" and path.name != ".gitkeep":
            errors.append(f"{path.relative_to(root).as_posix()}: unexpected file in places/")

    for path in iter_place_files(root):
        record, file_errors = check_place_file(root, path, validator, now)
        errors += file_errors
        if record is None or "id" not in record:
            continue
        if record["id"] in places:
            errors.append(f"{path.relative_to(root).as_posix()}: id {record['id']} used twice")
        places[record["id"]] = record
        if record.get("status") == "merged":
            continue  # a tombstone's OSM links now belong to the record it was merged into
        osm = record.get("osm")
        keys = []
        if isinstance(osm, dict) and "type" in osm and "id" in osm:
            keys.append((osm["type"], osm["id"]))
        keys += [(m["type"], m["id"]) for m in record.get("merged_osm", []) if isinstance(m, dict)]
        for key in keys:
            if key in osm_owner:
                errors.append(
                    f"{record['id']}: same OSM object {key[0]}/{key[1]} as {osm_owner[key]}"
                )
            else:
                osm_owner[key] = record["id"]

    # Tombstones: status "merged" and merged_into go together, and
    # merged_into names a record that is not itself merged.
    for place_id, record in places.items():
        merged = record.get("status") == "merged"
        target = record.get("merged_into")
        if merged and target is None:
            errors.append(f"{place_id}: status is merged but merged_into is missing")
        elif not merged and target is not None:
            errors.append(f"{place_id}: merged_into is set but status is not merged")
        elif merged and target not in places:
            errors.append(f"{place_id}: merged_into {target} is not a place")
        elif merged and places[target].get("status") == "merged":
            errors.append(f"{place_id}: merged_into {target} is itself merged; point at the place that is left")
    return places, errors


def check_blocked(root: Path) -> list[str]:
    """Problems with moderation/blocked_contributors.json. A missing file is fine."""
    path = blocked_path(root)
    where = "moderation/blocked_contributors.json"
    errors = [
        f"{p.relative_to(root).as_posix()}: unexpected file in moderation/"
        for p in sorted((root / "moderation").rglob("*"))
        if p.is_file() and p not in (path, distinct_path(root), removed_path(root), *(root / "moderation" / name for name in MODERATION_FILES))
    ]
    if not path.exists():
        return errors
    try:
        text = path.read_bytes().decode("utf-8")
        blocked = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return errors + [f"{where}: not valid UTF-8 JSON: {exc}"]
    schema = schema_errors(load_validator("blocked_contributors.schema.json"), blocked, where)
    if schema:
        return errors + schema
    if text != dump_record(blocked):
        errors.append(f"{where}: not in canonical form (sorted keys, 2-space indent, one trailing newline)")
    ids = [entry["contributor"] for entry in blocked["contributors"]]
    if ids != sorted(ids):
        errors.append(f"{where}: contributors must be sorted by contributor")
    if len(ids) != len(set(ids)):
        errors.append(f"{where}: a contributor is listed twice")
    return errors


def check_removed(root: Path) -> list[str]:
    """Problems with moderation/removed_reviews.json. A missing file is fine."""
    path = removed_path(root)
    where = "moderation/removed_reviews.json"
    if not path.exists():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
        removed = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{where}: not valid UTF-8 JSON: {exc}"]
    errors = schema_errors(load_validator("removed_reviews.schema.json"), removed, where)
    if errors:
        return errors
    if text != dump_record(removed):
        errors.append(f"{where}: not in canonical form (sorted keys, 2-space indent, one trailing newline)")
    ids = [entry["review"] for entry in removed["reviews"]]
    if ids != sorted(ids):
        errors.append(f"{where}: reviews must be sorted by review")
    if len(ids) != len(set(ids)):
        errors.append(f"{where}: a review is listed twice")
    return errors


def check_distinct(root: Path, places: dict[str, dict]) -> list[str]:
    """Problems with moderation/distinct_places.json. A missing file is fine."""
    path = distinct_path(root)
    where = "moderation/distinct_places.json"
    if not path.exists():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
        distinct = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{where}: not valid UTF-8 JSON: {exc}"]
    schema = schema_errors(load_validator("distinct_places.schema.json"), distinct, where)
    if schema:
        return schema
    errors = []
    if text != dump_record(distinct):
        errors.append(f"{where}: not in canonical form (sorted keys, 2-space indent, one trailing newline)")
    pairs = [(entry["a"], entry["b"]) for entry in distinct["pairs"]]
    if pairs != sorted(pairs):
        errors.append(f"{where}: pairs must be sorted by a, then b")
    if len(pairs) != len(set(pairs)):
        errors.append(f"{where}: a pair is listed twice")
    for a, b in pairs:
        if a >= b:
            errors.append(f"{where}: {a} and {b}: a must sort before b")
        for place_id in (a, b):
            if place_id not in places:
                errors.append(f"{where}: {place_id} is not a place")
    return errors


def check_confirmed_kinds(root: Path, places: dict[str, dict], now: str | None = None) -> list[str]:
    """Problems with moderation/confirmed_kinds.json. A missing file is fine."""
    path = confirmed_path(root)
    where = "moderation/confirmed_kinds.json"
    if not path.exists():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
        confirmed = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{where}: not valid UTF-8 JSON: {exc}"]
    schema = schema_errors(load_validator("confirmed_kinds.schema.json"), confirmed, where)
    if schema:
        return schema
    errors = []
    if text != dump_record(confirmed):
        errors.append(f"{where}: not in canonical form (sorted keys, 2-space indent, one trailing newline)")
    ids = [entry["id"] for entry in confirmed["places"]]
    if ids != sorted(ids):
        errors.append(f"{where}: places must be sorted by id")
    if len(ids) != len(set(ids)):
        errors.append(f"{where}: a place is listed twice")
    for entry in confirmed["places"]:
        if entry["id"] not in places:
            errors.append(f"{where}: {entry['id']} is not a place")
        if KIND_GROUP.get(entry["kind"]) != "overnight":
            errors.append(f"{where}: {entry['id']}: {entry['kind']} is not a kind of place to stay")
        # Allow a day: a check dated in Australia can be a day ahead of UTC.
        if now and entry["added"] > (date.fromisoformat(now[:10]) + timedelta(days=1)).isoformat():
            errors.append(f"{where}: {entry['id']}: added {entry['added']} is in the future")
    if not errors:
        for place_id in unapplied(root, places):
            errors.append(f"{where}: {place_id} has not been written to its record: run python -m pipeline.confirmed_kinds to apply it")
    return errors


def check_do_not_match(root: Path, places: dict[str, dict]) -> list[str]:
    """Problems with moderation/commons-do-not-match.json. A missing file is fine."""
    path = root / "moderation" / "commons-do-not-match.json"
    where = "moderation/commons-do-not-match.json"
    if not path.exists():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
        listed = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{where}: not valid UTF-8 JSON: {exc}"]
    schema = schema_errors(load_validator("commons_do_not_match.schema.json"), listed, where)
    if schema:
        return schema
    errors = []
    if text != dump_record(listed):
        errors.append(f"{where}: not in canonical form (sorted keys, 2-space indent, one trailing newline)")
    pairs = [(entry["place"], entry["file"]) for entry in listed["pairs"]]
    if pairs != sorted(pairs):
        errors.append(f"{where}: pairs must be sorted by place, then file")
    if len(pairs) != len(set(pairs)):
        errors.append(f"{where}: a pair is listed twice")
    for place_id in sorted({place for place, _ in pairs}):
        if place_id not in places:
            errors.append(f"{where}: {place_id} is not a place")
    return errors


def check_reviews(root: Path, places: dict[str, dict]) -> list[str]:
    validator = load_validator("review.schema.json")
    errors: list[str] = []
    seen_ids: set[str] = set()
    blocked = load_blocked(root) if not check_blocked(root) else set()
    removed = load_removed(root) if not check_removed(root) else set()
    stars_by_place: dict[str, list[int]] = {}

    for path in sorted((root / "reviews").rglob("*")):
        if path.is_file() and path.suffix != ".ndjson" and path.name != ".gitkeep":
            errors.append(f"{path.relative_to(root).as_posix()}: unexpected file in reviews/")

    for path in iter_review_files(root):
        where = f"reviews/{path.name}"
        place_id = path.stem
        if place_id not in places:
            errors.append(f"{where}: no such place {place_id}")
        raw = path.read_bytes()
        if b"\r" in raw:
            errors.append(f"{where}: use LF line endings")
        if raw and not raw.endswith(b"\n"):
            errors.append(f"{where}: missing trailing newline")
        previous_id = None
        for number, line in enumerate(raw.decode("utf-8", errors="replace").split("\n"), 1):
            if not line.strip():
                continue
            here = f"{where} line {number}"
            try:
                review = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{here}: not valid JSON: {exc}")
                continue
            line_errors = schema_errors(validator, review, here)
            errors += line_errors
            if line_errors or not isinstance(review, dict):
                continue
            if line != dump_line(review):
                errors.append(f"{here}: not in canonical form (compact JSON, sorted keys)")
            if previous_id is not None and review["id"] <= previous_id:
                errors.append(f"{here}: lines must be sorted by id")
            previous_id = review["id"]
            if review["place"] != place_id:
                errors.append(f"{here}: place {review['place']} does not match file name")
            if review["id"] in seen_ids:
                errors.append(f"{here}: review id {review['id']} used twice")
            seen_ids.add(review["id"])
            if review["id"] in removed:
                errors.append(f"{here}: review {review['id']} was removed (moderation/removed_reviews.json) and must not be added again")
            for reason in text_problems(review["text"]):
                errors.append(f"{here}: text contains {reason}")
            if is_visible(review, blocked):
                stars_by_place.setdefault(place_id, []).append(review["stars"])

    reviewed = {path.stem for path in iter_review_files(root)}
    # The rating on each place must agree with its visible reviews. A tombstone keeps
    # the rating it had, but its reviews have moved, so it may have none.
    for place_id, record in places.items():
        stars = stars_by_place.get(place_id, [])
        rating = record.get("rating")
        if record.get("status") == "merged":
            if place_id in reviewed:
                errors.append(f"{place_id}: is merged, its reviews belong to {record.get('merged_into')}")
            continue
        if not stars:
            if rating is not None:
                errors.append(f"{place_id}: rating is set but the place has no visible reviews")
            continue
        if rating is None:
            errors.append(f"{place_id}: has {len(stars)} visible reviews but rating is null")
            continue
        expected = {"count": len(stars), "mean": rating_mean(stars)}
        if rating != expected:
            errors.append(
                f"{place_id}: rating {rating} does not match its reviews, expected {expected}"
            )
    return errors


def check_no_fees(root: Path) -> list[str]:
    """Fee reports are retired: an apply run that still writes them is refused here."""
    if (root / "fees").exists():
        return ["fees/: fee reports are no longer collected; the charge facts hold what a place publishes"]
    return []


def check_commons(root: Path) -> list[str]:
    """commons/matches.ndjson: each line valid, canonical and sorted by place.

    A line may name a place merged since it was checked: pipeline.commons drops it
    on its next run and the release leaves it out, so it is not an error here.
    """
    path = root / "commons" / "matches.ndjson"
    if not path.exists():
        return []
    validator = load_validator("commons.schema.json")
    where = "commons/matches.ndjson"
    errors: list[str] = []
    raw = path.read_bytes()
    if b"\r" in raw:
        errors.append(f"{where}: use LF line endings")
    if raw and not raw.endswith(b"\n"):
        errors.append(f"{where}: missing trailing newline")
    previous = None
    for number, line in enumerate(raw.decode("utf-8", errors="replace").split("\n"), 1):
        if not line.strip():
            continue
        here = f"{where} line {number}"
        try:
            match = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{here}: not valid JSON: {exc}")
            continue
        line_errors = schema_errors(validator, match, here)
        errors += line_errors
        if line_errors:
            continue
        if line != dump_line(match):
            errors.append(f"{here}: not in canonical form (compact JSON, sorted keys)")
        if previous is not None and match["place"] <= previous:
            errors.append(f"{here}: lines must be sorted by place, each place once")
        previous = match["place"]
    return errors


def check_localities(root: Path) -> list[str]:
    """localities/localities.ndjson: each line valid, canonical and sorted by osm_id. A missing file is fine."""
    path = root / LOCALITIES_FILE
    if not path.exists():
        return []
    validator = load_validator("locality.schema.json")
    where = str(LOCALITIES_FILE)
    errors: list[str] = []
    raw = path.read_bytes()
    if b"\r" in raw:
        errors.append(f"{where}: use LF line endings")
    if raw and not raw.endswith(b"\n"):
        errors.append(f"{where}: missing trailing newline")
    previous = None
    for number, line in enumerate(raw.decode("utf-8", errors="replace").split("\n"), 1):
        if not line.strip():
            continue
        here = f"{where} line {number}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{here}: not valid JSON: {exc}")
            continue
        line_errors = schema_errors(validator, row, here)
        errors += line_errors
        if line_errors:
            continue
        if line != dump_line(row):
            errors.append(f"{here}: not in canonical form (compact JSON, sorted keys)")
        if previous is not None and row["osm_id"] <= previous:
            errors.append(f"{here}: lines must be sorted by osm_id, each locality once")
        previous = row["osm_id"]
    return errors


def validate_repo(root: Path, now: str | None = None) -> list[str]:
    """Every problem found in the repository, as readable lines. Empty means valid.

    now is the time last_confirmed may not pass, the current time by default.
    """
    root = Path(root)
    places, errors = check_places(root, now or utc_now())
    errors += check_blocked(root)
    errors += check_removed(root)
    errors += check_distinct(root, places)
    errors += check_confirmed_kinds(root, places, now)
    errors += check_do_not_match(root, places)
    errors += check_reviews(root, places)
    errors += check_no_fees(root)
    errors += check_commons(root)
    errors += check_localities(root)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."), help="data repository root")
    parser.add_argument("--release-dir", type=Path, help="also check the release built into this directory")
    args = parser.parse_args(argv)

    errors = validate_repo(args.root)
    if args.release_dir is not None:
        errors += validate_release(args.release_dir)
    for error in errors:
        print(error)
    if errors:
        print(f"{len(errors)} problem(s) found", file=sys.stderr)
        return 1
    print("All place and review files are valid", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
