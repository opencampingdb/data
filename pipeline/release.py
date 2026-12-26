"""Build the release files: places.ndjson.gz, reviews.ndjson.gz,
merged.ndjson.gz, commons.ndjson.gz and manifest.json, and the place index for
feedback intakes.

Usage:
    python -m pipeline.release --root . --out dist [--repository opencampingdb/data]

The data version and the generated time default to the current git commit
(its commit time and short hash), so building the same commit twice gives
byte-identical files. Both can be set by hand with --data-version and
--generated.

Released records carry the facts set by the rules in schema/fact_rules.json,
with the source rule and the rule's name in fact_rules, wherever no other
source gives a value. Place files in places/ never hold them.

The release also ships the licence texts and NOTICE (LICENCE_FILES), copied
byte for byte from the repository this pipeline runs from. NOTICE names every
source and carries the notices their licences need.

place-index.ndjson.gz is not a release file and the manifest leaves it out.
It holds one line per released place, sorted by id: {"cell", "fact_dates",
"fact_sources", "facts", "id"}, where cell is the whole-degree map cell
[floor(lon), floor(lat)]. Its facts include the rule facts, and leave out INDEX_LEFT_OUT: the
facts no feedback can set, whose bulk would only push a busy map cell past one intake call.
pipeline.place_index loads it into a feedback intake, which decides feedback against it at send time.

The release tag is data-<commit time>, for example data-20261030T160000Z.
The manifest names it, and gives each file an absolute URL in that release,
so a manifest never points at files that have since changed.

The release also attaches the schema files and the Connecting-app place schema
(pipeline.connecting), which the organisation's GitHub Pages site serves at
their $id URLs, and the Swift and Kotlin place types that pipeline.connecting
--types generates from it. The manifest does not list them.
release_assets() is the list of files the release workflow attaches:
python -m pipeline.release --list-assets dist prints it, and fails when a
required file is missing. The Swift and Kotlin types are not required: they
need node and the npm registry, and a release without them still publishes,
with a warning.
"""

import argparse
import gzip
import io
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .addresses import load_address_file, with_address
from .commons import load_do_not_match, without_listed
from .connecting import CONNECTING_SCHEMA_FILE, SCHEMA_FILES, TYPE_FILES, write_schemas
from .labels import labels_for, with_label
from .localities import load_localities
from .common import (
    ATTRIBUTION,
    LICENCE,
    dump_line,
    is_visible,
    iter_review_files,
    load_blocked,
    load_places,
    sha256_of,
    with_osm_dates,
    with_rule_facts,
    with_rule_status,
    write_text,
)

# 1: the first record format. 2: kinds are the OTWD vocabulary and records
# carry a group. 3: osm.timestamp and fact_dates say how fresh a place is.
# 4: last_confirmed, when a traveller last found the place there.
# 5: reviews carry contributor and visited_nearby, and hidden reviews and
# reviews from blocked contributors are left out.
# 6: fees.ndjson.gz, what travellers paid per night in the last 24 months.
# 7: site features, more kinds, and fee may be "donation".
# 8: photos.ndjson.gz. 9: photos.ndjson.gz gone again: Open Camping DB holds no photos.
# 10: places travellers added carry standing, and held and hidden ones are left out.
# 11: fact_sources may be community_report.
# 11.1: commons.ndjson.gz, freely licensed Wikimedia Commons photos matched to places to stay.
# 12: fact_sources may be rule, with the rule's name in fact_rules (schema/fact_rules.json).
# 12.1: the kind reserve_campsite.
# 12.2: ocdb.sqlite.gz, the release as an SQLite database, and changesets to it
# from earlier releases (pipeline.database), with layout_version.
# 12.3: the facts nearest_beach, sharks and marine_stingers.
# 12.4: the facts fuels, air, hot_water, toilet_type, operator and nearest_boat_ramp.
# 12.5: the fact nearest_major_road, motorbikes from OSM, and seasonal_closure retired.
# 13: fees.ndjson.gz and the fees table of ocdb.sqlite.gz are gone: what travellers
# paid is no longer collected. The facts charge, charge_conditional and charge_powered
# hold what a place publishes, and osm.check_dates says when a mapper checked a charge.
# 13.1: the facts locality and lga, and the localities table of ocdb.sqlite.gz (layout 3).
# 13.2: the facts protected_area, nearest_waterway and nearest_feature, and label on an
# unnamed place to stay.
# 13.3: fact_sources may be overture (a gap fill from Overture Maps), and Overture
# candidates are released: places with osm null whose name and location come from
# overture, with standing. Raised as a minor change by decision (opencampingdb/data#187).
# 13.4: fact_dates also dates each value from OSM, with osm.timestamp, when the record has one.
# 13.5: the manifest's database and changesets entries carry unpacked_bytes, and a changeset
# at least as large unpacked as the database is not listed (pipeline.database).
# 13.6: every address is completed from G-NAF and the suburb boundaries (pipeline.addresses):
# fact_sources may be gnaf, and an address may hold only suburb, state and postcode.
# Raised as a minor change by decision (opencampingdb/data#349).
# 13.7: the fact entrances, where a place that is an area is entered from the road.
# 13.8: a place to stay whose name says it can't be stayed at is released closed, with the
# source rule for status and the rule's name under fact_rules.status (opencampingdb/data#379).
# Raise FORMAT_VERSION only when a reader of the previous format would misread the
# records: a field removed or renamed, a meaning changed, or a new value in an
# existing field other than kind, fact_sources and vehicle_access. Announce it in an issue first ("Format versions" in
# docs/connecting/format-and-updates.md). An additive change (a new optional
# field or file, records left out, a new kind, fact_sources or vehicle_access value)
# raises FORMAT_MINOR instead, and FORMAT_MINOR goes back to 0 when FORMAT_VERSION rises.
FORMAT_VERSION = 13
FORMAT_MINOR = 8
# New places with these standings wait for a person or were taken down.
UNRELEASED_STANDINGS = {"held", "hidden"}
DEFAULT_REPOSITORY = "opencampingdb/data"
PLACE_INDEX_FILE = "place-index.ndjson.gz"
# The licence texts and NOTICE, shipped beside the data files. Overture places
# need the CDLA Permissive 2.0 text and, for Foursquare's records, the Apache 2.0 text.
LICENCE_FILES = (
    "LICENSE",
    "LICENSE-CONTENTS",
    "LICENSE-APACHE-2.0",
    "LICENSE-CDLA-PERMISSIVE-2.0",
    "NOTICE",
)
LICENCE_ROOT = Path(__file__).resolve().parent.parent


def release_tag(data_version: str) -> str:
    """data-<timestamp> from a data_version of the form <timestamp>-<short sha>."""
    return "data-" + data_version.split("-")[0]


def asset_url(repository: str, tag: str, name: str) -> str:
    return f"https://github.com/{repository}/releases/download/{tag}/{name}"


def gzip_bytes(data: bytes) -> bytes:
    """Gzip with no file name and a zero timestamp, so equal input gives equal output."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, compresslevel=9, mtime=0) as f:
        f.write(data)
    return buffer.getvalue()


def places_ndjson(root: Path) -> tuple[bytes, int]:
    """Every place record except merged ones (tombstones) and held or hidden new places, one per line, sorted by id.

    Each record carries the facts its kind's rules set (pipeline.common.with_rule_facts),
    the closed status a name rule sets on a place to stay (pipeline.common.with_rule_status),
    a date for each value from OSM (pipeline.common.with_osm_dates), its address
    completed from addresses/gnaf.ndjson (pipeline.addresses.with_address) and, for an
    unnamed place to stay, its label (pipeline.labels).
    """
    places = load_places(root)
    addresses = load_address_file(root)
    kept = [
        with_osm_dates(with_rule_status(with_rule_facts(with_address(places[place_id], addresses.get(place_id)))))
        for place_id in sorted(places)
        if places[place_id].get("status") != "merged"
        and places[place_id].get("standing") not in UNRELEASED_STANDINGS
    ]
    labels = labels_for(kept, localities=load_localities(root))
    lines = [dump_line(with_label(record, labels.get(record["id"]))) + "\n" for record in kept]
    return "".join(lines).encode("utf-8"), len(lines)


def cell_of(location: dict) -> tuple[int, int]:
    """The whole-degree map cell a location is in. 180 east and 90 north fall in the last cell."""
    return min(math.floor(location["lon"]), 179), min(math.floor(location["lat"]), 89)


# Facts the place index leaves out: only the extract sets them (OSM_ONLY_FACTS), so no
# feedback is ever decided against them, and they would double the size of a city's map cell.
INDEX_LEFT_OUT = ("locality", "lga", "protected_area", "nearest_waterway", "nearest_feature", "entrances")


def index_part(values: dict) -> dict:
    """A facts, fact_sources or fact_dates object without the INDEX_LEFT_OUT keys."""
    return {key: value for key, value in values.items() if key not in INDEX_LEFT_OUT}


def place_index_ndjson(root: Path) -> tuple[bytes, int]:
    """One index line for each place places.ndjson.gz holds, sorted by id."""
    addresses = load_address_file(root)
    places = {place_id: with_rule_facts(with_address(record, addresses.get(place_id))) for place_id, record in load_places(root).items()}
    lines = [
        dump_line({
            "id": place_id,
            "cell": list(cell_of(places[place_id]["location"])),
            "facts": index_part(places[place_id].get("facts", {})),
            "fact_sources": index_part(places[place_id].get("fact_sources", {})),
            "fact_dates": index_part(places[place_id].get("fact_dates", {})),
        }) + "\n"
        for place_id in sorted(places)
        if places[place_id].get("status") != "merged"
        and places[place_id].get("standing") not in UNRELEASED_STANDINGS
    ]
    return "".join(lines).encode("utf-8"), len(lines)


def merged_ndjson(root: Path) -> tuple[bytes, int]:
    """One {"id", "merged_into"} line per tombstone, sorted by id, so apps can redirect old ids."""
    places = load_places(root)
    lines = [
        dump_line({"id": place_id, "merged_into": places[place_id]["merged_into"]}) + "\n"
        for place_id in sorted(places)
        if places[place_id].get("status") == "merged"
    ]
    return "".join(lines).encode("utf-8"), len(lines)


def reviews_ndjson(root: Path) -> tuple[bytes, int]:
    """Every visible review, grouped by place in id order, each file's lines in their id order.

    Hidden reviews and reviews from blocked contributors are left out.
    """
    blocked = load_blocked(root)
    lines = []
    for path in iter_review_files(root):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    review = json.loads(line)
                    if is_visible(review, blocked):
                        lines.append(dump_line(review) + "\n")
    return "".join(lines).encode("utf-8"), len(lines)


def commons_ndjson(root: Path, released: set[str]) -> tuple[bytes, int]:
    """One {"place", "files"} line per released place with a Commons match, sorted by place id.

    commons/matches.ndjson is written by pipeline.commons. Places checked with no
    match, places the release leaves out and the place and file pairs on
    moderation/commons-do-not-match.json are left out here too.
    """
    path = root / "commons" / "matches.ndjson"
    listed = load_do_not_match(root)
    lines = []
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    match = json.loads(line)
                    files = without_listed(match["place"], match["files"], listed)
                    if files and match["place"] in released:
                        lines.append((match["place"], dump_line({"place": match["place"], "files": files}) + "\n"))
    lines.sort()
    return "".join(line for _, line in lines).encode("utf-8"), len(lines)


def closed_by_rule(root: Path) -> list[dict]:
    """The released places a name rule closes (pipeline.common.with_rule_status), in id order."""
    places = load_places(root)
    return [
        closed
        for place_id in sorted(places)
        if places[place_id].get("standing") not in UNRELEASED_STANDINGS
        and (closed := with_rule_status(places[place_id])) is not places[place_id]
    ]


def released_ids(root: Path) -> set[str]:
    places = load_places(root)
    return {
        place_id for place_id, record in places.items()
        if record.get("status") != "merged" and record.get("standing") not in UNRELEASED_STANDINGS
    }


def write_asset(out_dir: Path, name: str, raw: bytes, count: int, url: str) -> dict:
    """Gzip and write one data file, and return its manifest entry."""
    data = gzip_bytes(raw)
    (out_dir / name).write_bytes(data)
    return {
        "file": name,
        "url": url,
        "sha256": sha256_of(data),
        "bytes": len(data),
        "count": count,
    }


def build_release(
    root: Path,
    out_dir: Path,
    data_version: str,
    generated: str,
    release: str | None = None,
    repository: str = DEFAULT_REPOSITORY,
) -> dict:
    """Write the data files, manifest.json, the licence texts, the schemas and the place index into out_dir and return the manifest.

    release defaults to data-<timestamp> taken from data_version.
    """
    release = release or release_tag(data_version)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    places_raw, places_count = places_ndjson(root)
    reviews_raw, reviews_count = reviews_ndjson(root)
    merged_raw, merged_count = merged_ndjson(root)
    index_raw, _ = place_index_ndjson(root)
    commons_raw, commons_count = commons_ndjson(root, released_ids(root))
    (out_dir / PLACE_INDEX_FILE).write_bytes(gzip_bytes(index_raw))
    for name in LICENCE_FILES:
        (out_dir / name).write_bytes((LICENCE_ROOT / name).read_bytes())
    write_schemas(out_dir)

    manifest = {
        "format_version": FORMAT_VERSION,
        "format_minor": FORMAT_MINOR,
        "data_version": data_version,
        "release": release,
        "generated": generated,
        "places": write_asset(
            out_dir, "places.ndjson.gz", places_raw, places_count,
            asset_url(repository, release, "places.ndjson.gz"),
        ),
        "reviews": write_asset(
            out_dir, "reviews.ndjson.gz", reviews_raw, reviews_count,
            asset_url(repository, release, "reviews.ndjson.gz"),
        ),
        "merged": write_asset(
            out_dir, "merged.ndjson.gz", merged_raw, merged_count,
            asset_url(repository, release, "merged.ndjson.gz"),
        ),
        "commons": write_asset(
            out_dir, "commons.ndjson.gz", commons_raw, commons_count,
            asset_url(repository, release, "commons.ndjson.gz"),
        ),
        "licence": LICENCE,
        "attribution": ATTRIBUTION,
    }
    write_text(
        out_dir / "manifest.json",
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    return manifest


# The data files every release attaches, in the order they are listed.
DATA_FILES = (
    "manifest.json",
    "places.ndjson.gz",
    "reviews.ndjson.gz",
    "merged.ndjson.gz",
    "commons.ndjson.gz",
)


def missing_type_files(out_dir: Path) -> list[str]:
    """The TYPE_FILES that are missing or empty in out_dir."""
    out_dir = Path(out_dir)
    return [
        name for name in TYPE_FILES
        if not (out_dir / name).is_file() or not (out_dir / name).stat().st_size
    ]


def release_assets(out_dir: Path) -> list[Path]:
    """The files in out_dir the release attaches, in order.

    That is the data files, the database (pipeline.database) and any changesets,
    the licence texts, the schema files, the Connecting-app place schema and,
    when every one of them is there, the Swift and Kotlin types. Raises
    FileNotFoundError naming every required file that is missing. A release
    whose types could not be generated (missing_type_files) carries on without
    them. The place index is never attached.
    """
    from .database import DATABASE_FILE  # pipeline.database imports this module

    out_dir = Path(out_dir)
    changesets = sorted(path.name for path in out_dir.glob("changeset-*.bin.gz"))
    after = [*LICENCE_FILES, *SCHEMA_FILES, CONNECTING_SCHEMA_FILE]
    missing = [
        name for name in (*DATA_FILES, DATABASE_FILE, *after) if not (out_dir / name).is_file()
    ]
    if missing:
        raise FileNotFoundError(f"{out_dir} is missing release files: {', '.join(missing)}")
    types = [] if missing_type_files(out_dir) else list(TYPE_FILES)
    return [out_dir / name for name in (*DATA_FILES, DATABASE_FILE, *changesets, *after, *types)]


def git_version(root: Path) -> tuple[str, str]:
    """(data_version, generated) from the current commit in root."""
    out = subprocess.run(
        ["git", "-C", str(root), "log", "-1", "--format=%ct %h"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    when = datetime.fromtimestamp(int(out[0]), timezone.utc)
    return f"{when:%Y%m%dT%H%M%SZ}-{out[1]}", f"{when:%Y-%m-%dT%H:%M:%SZ}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."), help="data repository root")
    parser.add_argument(
        "--list-assets",
        type=Path,
        metavar="DIR",
        help="print the files in DIR the release attaches, one per line, and build nothing",
    )
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--data-version", help="default: <commit time>-<short sha>")
    parser.add_argument("--generated", help="default: commit time, ISO 8601 UTC")
    parser.add_argument(
        "--repository",
        default=DEFAULT_REPOSITORY,
        help=f"owner/name used in the asset URLs (default {DEFAULT_REPOSITORY})",
    )
    args = parser.parse_args(argv)

    if args.list_assets is not None:
        try:
            assets = release_assets(args.list_assets)
        except FileNotFoundError as exc:
            print(exc, file=sys.stderr)
            return 1
        types_missing = missing_type_files(args.list_assets)
        if types_missing:
            print(
                f"warning: the release goes without the Swift and Kotlin types "
                f"({', '.join(types_missing)} missing or empty in {args.list_assets})",
                file=sys.stderr,
            )
        for path in assets:
            print(path)
        return 0

    data_version, generated = args.data_version, args.generated
    if not data_version or not generated:
        git_data_version, git_generated = git_version(args.root)
        data_version = data_version or git_data_version
        generated = generated or git_generated

    manifest = build_release(args.root, args.out, data_version, generated, repository=args.repository)
    for record in closed_by_rule(args.root):
        print(f"closed by {record['fact_rules']['status']}: {record['id']} {record['name']}", file=sys.stderr)
    # ASCII escapes keep the log readable on consoles that are not UTF-8.
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
