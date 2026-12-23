"""Constants and helpers shared by every pipeline step.

Everything that decides how a file looks on disk lives here, so that sync,
release and validate all agree on one canonical form.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"

# Place kinds and their groups, from schema/kinds.json: the OTWD site_types
# vocabulary plus the Open Camping DB extensions, in file order.
_VOCABULARY = json.loads((SCHEMA_DIR / "kinds.json").read_text(encoding="utf-8"))
GROUPS = tuple(_VOCABULARY["groups"])
KINDS = tuple(entry["code"] for entry in _VOCABULARY["kinds"])
KIND_GROUP = {entry["code"]: entry["group"] for entry in _VOCABULARY["kinds"]}
KIND_LABEL = {entry["code"]: entry["label"] for entry in _VOCABULARY["kinds"]}

# Every fact key a place record may carry.
FACT_KEYS = (
    "fee",
    "power",
    "pets",
    "pets_months",
    "tents",
    "caravans",
    "toilets",
    "showers",
    "drinking_water",
    "dump_station",
    "max_stay",
    "opening_hours",
    "charge",
    "charge_conditional",
    "charge_powered",
    "website",
    "phone",
    "access",
    "entry",
    "water_type",
    "booking_url",
    "booking_required",
    "wheelchair",
    "generators",
    "motorhomes",
    "camper_trailers",
    "motorbikes",
    "big_rigs",
    "non_drinking_water",
    "laundry",
    "kitchen",
    "bbq",
    "drive_through",
    "ensuite_sites",
    "bins",
    "picnic_tables",
    "campfires",
    "cabins",
    "pub",
    "swimming",
    "fishing",
    "walking_tracks",
    "scenery",
    "wildlife",
    "playground",
    "games_room",
    "shade",
    "cycling_tracks",
    "offroad_tracks",
    "boat_ramp_nearby",
    "near_road",
    "telstra_signal",
    "mobile_signal",
    "wifi",
    "tv_reception",
    "pet_sitting",
    "fuel",
    "lpg",
    "car_wash",
    "vehicle_storage",
    "self_contained_only",
    "crocodiles",
    "sharks",
    "marine_stingers",
    "seasonal_closure",
    "dangerous_when_wet",
    "over_50s",
    "nudist",
    "brand",
    "fuels",
    "air",
    "hot_water",
    "toilet_type",
    "operator",
    "email",
    "phone_2",
    "facebook",
    "instagram",
    "tiktok",
    "x",
    "vehicle_access",
    "nearest_beach",
    "nearest_boat_ramp",
    "nearest_major_road",
    "entrances",
    "locality",
    "lga",
    "protected_area",
    "nearest_waterway",
    "nearest_feature",
)

# Nearby facts the extract works out from other OSM objects at each sync.
# Their source is always osm: no fact report, contributor or owner sets them.
OSM_ONLY_FACTS = (
    "nearest_beach",
    "nearest_boat_ramp",
    "nearest_major_road",
    "entrances",
    "locality",
    "lga",
    "protected_area",
    "nearest_waterway",
    "nearest_feature",
)

# Keys fact_sources may hold besides the facts. A missing name, location or
# kind entry means the value comes from OSM. status and description never
# come from OSM, so their entries say who set them.
EXTRA_SOURCE_KEYS = ("name", "location", "kind", "status", "description")

# Where a value came from: OpenStreetMap, app feedback, a place or closure
# contributed directly to Open Camping DB, the place's verified owner,
# anonymous community reports from public camping groups, imported in bulk,
# or Overture Maps, which only fills gaps (any other source replaces it).
SOURCES = ("osm", "feedback", "contributed", "owner", "community_report", "overture")

# Kinds that are buildings to stay in rather than camp sites. The double
# mapping challenge leaves them out, and an automatic merge of one with a
# camp site marks it as a part of that place.
ROOFED_KINDS = ("roofed_accommodation", "backpacker_hostel")

# Sources whose values never go back to OSM, in any form: not as a
# MapRoulette task, not as an OSM note.
NOT_FOR_OSM = ("contributed", "community_report", "rule", "overture", "gnaf")

# The source of a fact the release sets by a documented rule
# (schema/fact_rules.json). It is never stored in places/: only released
# records and the place index carry it, with the rule's name in fact_rules.
RULE = "rule"

# The rules, in file order: {"rule", "kind", "fact", "value"}.
FACT_RULES = tuple(json.loads((SCHEMA_DIR / "fact_rules.json").read_text(encoding="utf-8"))["rules"])
RULE_NAMES = tuple(rule["rule"] for rule in FACT_RULES)


def with_rule_facts(record: dict) -> dict:
    """The record as released: each rule for its kind sets its fact where the record has no value.

    Returns a new record with the fact, the source rule in fact_sources and the
    rule's name in fact_rules. A value from any source wins over a rule, and a
    rule fact has no fact_dates entry. The record passed in is not changed.
    """
    rules = [rule for rule in FACT_RULES if rule["kind"] == record.get("kind") and rule["fact"] not in record.get("facts", {})]
    if not rules:
        return record
    released = dict(record)
    released["facts"] = dict(record.get("facts", {}))
    released["fact_sources"] = dict(record.get("fact_sources", {}))
    released["fact_rules"] = dict(record.get("fact_rules", {}))
    for rule in rules:
        released["facts"][rule["fact"]] = rule["value"]
        released["fact_sources"][rule["fact"]] = RULE
        released["fact_rules"][rule["fact"]] = rule["rule"]
    return released

# The name rules that close a place to stay, in file order (schema/fact_rules.json).
STATUS_RULES = tuple(
    {**rule, "regex": re.compile(rule["pattern"], re.IGNORECASE)}
    for rule in json.loads((SCHEMA_DIR / "fact_rules.json").read_text(encoding="utf-8"))["status_rules"]
)
STATUS_RULE_NAMES = tuple(rule["rule"] for rule in STATUS_RULES)


def with_rule_status(record: dict) -> dict:
    """The record as released: a place to stay whose name says it can't be stayed at is closed by rule.

    Applies only to a place in the overnight group that is open and has no status
    source of its own, so a status from any source wins. Returns a new record with
    status closed, the source rule for status and the rule's name in fact_rules,
    or the record itself when no rule applies. The record passed in is not changed.
    """
    name = record.get("name")
    if (
        not name
        or record.get("group") != "overnight"
        or record.get("status") != "open"
        or "status" in record.get("fact_sources", {})
    ):
        return record
    for rule in STATUS_RULES:
        if record.get("kind") not in rule["not_kinds"] and rule["regex"].search(name):
            released = dict(record)
            released["status"] = "closed"
            released["fact_sources"] = {**record.get("fact_sources", {}), "status": RULE}
            released["fact_rules"] = {**record.get("fact_rules", {}), "status": rule["rule"]}
            return released
    return record


def with_osm_dates(record: dict) -> dict:
    """The record as released: each fact_sources entry that is osm dated with osm.timestamp.

    osm.timestamp is when the OSM object was last edited, so it is the newest an
    OSM value can be. Returns a new record with those fact_dates entries, or the
    same record when it has no osm.timestamp or no OSM values. The record passed
    in is not changed. Files in places/ never hold these dates.
    """
    stamp = (record.get("osm") or {}).get("timestamp")
    from_osm = [key for key, source in record.get("fact_sources", {}).items() if source == "osm"]
    if stamp is None or not from_osm:
        return record
    released = dict(record)
    released["fact_dates"] = {**record.get("fact_dates", {}), **{key: stamp for key in from_osm}}
    return released


# The source of values imported from anonymous community reports. A place
# whose name or location has this source is never passed to OSM at all.
COMMUNITY_REPORT = "community_report"

# The source of a gap fill from Overture Maps. Any value from another source
# replaces it: the OSM sync drops it as soon as OSM gives a value, unless a
# person took it over OSM's (TAKEN_FILE).
OVERTURE = "overture"

# The Overture values a person or the AI reviewer chose over OSM's in
# "Overture differs": {"taken": [{"place", "fact", "value"}]}. The importer
# writes each one sourced overture, and the OSM sync leaves it alone while the
# record still holds that value.
TAKEN_FILE = Path("overture") / "taken.json"


def load_taken(root: Path) -> dict[tuple[str, str], object]:
    """The taken Overture values, (place id, fact) to value. Empty when the file is missing."""
    path = Path(root) / TAKEN_FILE
    if not path.exists():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8"))["taken"]
    return {(entry["place"], entry["fact"]): entry["value"] for entry in entries}


def from_community_report(record: dict) -> bool:
    """True for a place whose name or location came from community reports."""
    sources = record.get("fact_sources", {})
    return COMMUNITY_REPORT in (sources.get("name"), sources.get("location"))

# pets_months: the months dogs are allowed at a seasonal place, one OSM month
# range of two different months, such as "May-Sep" or "Dec-Feb" (wrapping the
# year end). It converts to and from dog:conditional=yes @ (May-Sep).
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
PETS_MONTHS_PATTERN = r"^{m}-{m}$".format(m="(" + "|".join(MONTHS) + ")")


def pets_months_ok(value: str) -> bool:
    """True for one month range of two different months, such as "May-Sep"."""
    import re

    return bool(re.match(PETS_MONTHS_PATTERN, value)) and value[:3] != value[4:]

# The source of an address the release completes from G-NAF (pipeline.addresses).
GNAF = "gnaf"
ATTRIBUTION = "© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia"
LICENCE = "ODbL-1.0"

# Coordinates are stored with this many decimal places (about 11 cm).
COORD_PLACES = 6


def utc_now() -> str:
    """Current time as an ISO 8601 UTC string with whole seconds."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_of(data: bytes | Path) -> str:
    """The hex sha256 of some bytes, or of a file's contents read 1 MiB at a time."""
    digest = hashlib.sha256()
    if isinstance(data, Path):
        with data.open("rb") as f:
            while block := f.read(1 << 20):
                digest.update(block)
    else:
        digest.update(data)
    return digest.hexdigest()


def round_coord(value: float) -> float:
    """Round a latitude or longitude to the stored precision."""
    return round(value, COORD_PLACES)


def place_path(root: Path, place_id: str) -> Path:
    """Where a place record lives: places/<last 2 characters of id, lower case>/<id>.json.

    The end of a ULID is random, so records spread evenly over 1,024 folders.
    """
    return Path(root) / "places" / place_id[-2:].lower() / f"{place_id}.json"


def review_path(root: Path, place_id: str) -> Path:
    """Where the reviews for one place live: reviews/<place id>.ndjson (SPEC)."""
    return Path(root) / "reviews" / f"{place_id}.ndjson"


def dump_record(record: dict) -> str:
    """Canonical text of a place record file.

    Sorted keys, two-space indent, UTF-8 characters left as they are, and a
    trailing newline. The same record always gives the same text.
    """
    return json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def dump_line(obj: dict) -> str:
    """Canonical one-line JSON (review and fee lines, NDJSON output), without the newline.

    Compact, sorted keys, UTF-8 characters as they are.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def rating_mean(stars: list[int]) -> float:
    """Mean of star ratings rounded to 1 decimal place, half up (4.25 gives 4.3)."""
    mean = Decimal(sum(stars)) / Decimal(len(stars))
    return float(mean.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line endings on every platform."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def iter_place_files(root: Path):
    """Every place record file, in sorted path order."""
    return sorted((Path(root) / "places").glob("**/*.json"))


def iter_review_files(root: Path):
    """Every review file, in sorted path order."""
    return sorted((Path(root) / "reviews").glob("*.ndjson"))




def blocked_path(root: Path) -> Path:
    """The list of blocked contributors: moderation/blocked_contributors.json."""
    return Path(root) / "moderation" / "blocked_contributors.json"


def load_blocked(root: Path) -> set[str]:
    """Contributor ids on the blocked list. Empty when the file is missing."""
    path = blocked_path(root)
    if not path.exists():
        return set()
    entries = json.loads(path.read_text(encoding="utf-8")).get("contributors", [])
    return {entry["contributor"] for entry in entries if isinstance(entry, dict) and "contributor" in entry}


def removed_path(root: Path) -> Path:
    """Reviews a person removed, never to be added again: moderation/removed_reviews.json."""
    return Path(root) / "moderation" / "removed_reviews.json"


def load_removed(root: Path) -> set[str]:
    """Review ids on the removed list. Empty when the file is missing."""
    path = removed_path(root)
    if not path.exists():
        return set()
    entries = json.loads(path.read_text(encoding="utf-8")).get("reviews", [])
    return {entry["review"] for entry in entries if isinstance(entry, dict) and "review" in entry}


def distinct_path(root: Path) -> Path:
    """Pairs a person checked and found to be separate places: moderation/distinct_places.json."""
    return Path(root) / "moderation" / "distinct_places.json"


def load_distinct(root: Path) -> set[frozenset[str]]:
    """Place id pairs on the distinct list. Empty when the file is missing."""
    path = distinct_path(root)
    if not path.exists():
        return set()
    entries = json.loads(path.read_text(encoding="utf-8")).get("pairs", [])
    return {
        frozenset((entry["a"], entry["b"]))
        for entry in entries
        if isinstance(entry, dict) and "a" in entry and "b" in entry
    }


def is_visible(review: dict, blocked: set[str]) -> bool:
    """Whether a review is published and counts in the rating.

    A hidden review, or one from a blocked contributor, stays in the
    repository but is left out of the release and the rating.
    """
    return "hidden" not in review and review.get("contributor") not in blocked


def load_places(root: Path) -> dict[str, dict]:
    """All place records keyed by id."""
    places = {}
    for path in iter_place_files(root):
        record = json.loads(path.read_text(encoding="utf-8"))
        places[record["id"]] = record
    return places
