"""Tests for pipeline.release: building the published files."""

import gzip
import hashlib
import json
import os

import pytest

from pipeline import database
from pipeline.common import dump_line, dump_record, place_path
from pipeline.connecting import (
    CONNECTING_SCHEMA_FILE,
    KOTLIN_FILE,
    SCHEMA_FILES,
    SWIFT_FILE,
    generator_ready,
    write_types,
)
from pipeline.extract import extract_file
from pipeline.release import build_release, main, release_assets
from pipeline.sync import sync
from pipeline.validate import validate_repo

VERSION = "20261030T160000Z-abc1234"
GENERATED = "2026-10-30T16:00:00Z"


def add_review(repo, place_id, review_id, **changes):
    review = {
        "id": review_id,
        "place": place_id,
        "stars": 4,
        "text": "Quiet spot by the creek.",
        "visited": "2026-09",
        "created": "2026-10-01T10:00:00Z",
        "app": "example-app",
        "contributor": "ctr_0123456789abcdef",
        **changes,
    }
    path = repo / "reviews" / f"{place_id}.ndjson"
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(dump_line(review) + "\n")


def build(repo, out):
    return build_release(repo, out, data_version=VERSION, generated=GENERATED)


def test_release_files_and_manifest(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    place_ids = sorted(p.stem for p in (repo / "places").rglob("*.json"))
    add_review(repo, place_ids[0], "rev_01JBX0000000000000000000AA")

    out = tmp_path / "dist"
    manifest = build(repo, out)

    assert sorted(p.name for p in out.iterdir()) == sorted([
        "LICENSE",
        "LICENSE-APACHE-2.0",
        "LICENSE-CDLA-PERMISSIVE-2.0",
        "LICENSE-CONTENTS",
        "NOTICE",
        "commons.ndjson.gz",
        "manifest.json",
        "merged.ndjson.gz",
        "place-index.ndjson.gz",
        "places.ndjson.gz",
        "reviews.ndjson.gz",
        "blocked_contributors.schema.json",
        "commons.schema.json",
        "commons_do_not_match.schema.json",
        "confirmed_kinds.schema.json",
        "distinct_places.schema.json",
        "locality.schema.json",
        "place.schema.json",
        "removed_reviews.schema.json",
        "review.schema.json",
        "place.connecting.schema.json",
    ])
    # The manifest lists the data files only, as before.
    assert set(manifest) == {
        "format_version", "format_minor", "data_version", "release", "generated",
        "places", "reviews", "merged", "commons", "licence", "attribution",
    }
    places_bytes = (out / "places.ndjson.gz").read_bytes()
    lines = gzip.decompress(places_bytes).decode("utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == place_ids

    assert manifest == json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    # 13: fees.ndjson.gz is gone, and the charge facts arrive.
    assert manifest["format_version"] == 13
    # 13.2: the facts protected_area, nearest_waterway and nearest_feature, and label.
    # 13.3: the source overture, and Overture candidates (osm null, standing).
    assert manifest["format_minor"] == 8
    assert "fees" not in manifest
    assert manifest["data_version"] == VERSION
    assert manifest["generated"] == GENERATED
    assert manifest["licence"] == "ODbL-1.0"
    assert manifest["attribution"] == "© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia"
    assert manifest["release"] == "data-20261030T160000Z"
    assert manifest["places"] == {
        "file": "places.ndjson.gz",
        "url": "https://github.com/opencampingdb/data/releases/download/"
        "data-20261030T160000Z/places.ndjson.gz",
        "sha256": hashlib.sha256(places_bytes).hexdigest(),
        "bytes": len(places_bytes),
        "count": 3,
    }
    assert manifest["reviews"]["file"] == "reviews.ndjson.gz"
    assert manifest["reviews"]["url"].endswith("/data-20261030T160000Z/reviews.ndjson.gz")
    assert manifest["reviews"]["count"] == 1


def test_release_ships_the_licence_texts_and_notice(repo, tmp_path):
    out = tmp_path / "dist"
    manifest = build(repo, out)

    cdla = (out / "LICENSE-CDLA-PERMISSIVE-2.0").read_text(encoding="utf-8")
    assert cdla.startswith("Community Data License Agreement - Permissive - Version 2.0\n")
    assert "makes available the text of this agreement with the shared Data" in cdla
    apache = (out / "LICENSE-APACHE-2.0").read_text(encoding="utf-8")
    assert "Apache License" in apache and "Version 2.0, January 2004" in apache
    assert "Open Database License" in (out / "LICENSE").read_text(encoding="utf-8")
    assert "Database Contents License" in (out / "LICENSE-CONTENTS").read_text(encoding="utf-8")

    notice = (out / "NOTICE").read_text(encoding="utf-8")
    assert "    © OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia\n" in notice
    assert "Overture Maps Foundation" in notice
    for source in (
        "Meta", "Microsoft", "PinMeTo", "Krick", "RenderSEO", "DAC", "BrightQuery",
        "Birdeye", "Uberall", "OpenTravel Alliance", "AllThePlaces",
    ):
        assert f"Data from {source}. Available under" in notice
    assert "Data from Foursquare. Copyright 2024 Foursquare Labs, Inc. All rights reserved." in notice
    assert "Foursquare OS Places Notice" in notice
    assert "preserving the full content of this NOTICE.txt file" in notice

    # The attribution line credits OSM, Open Camping DB and Geoscape.
    assert manifest["attribution"] == "© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia"


def test_release_is_byte_identical_on_rerun(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    build(repo, tmp_path / "a")
    build(repo, tmp_path / "b")
    for name in ("manifest.json", "places.ndjson.gz", "reviews.ndjson.gz", "merged.ndjson.gz", "commons.ndjson.gz", "place-index.ndjson.gz"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_gzip_header_has_no_timestamp_or_name(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    build(repo, tmp_path / "dist")
    header = (tmp_path / "dist" / "places.ndjson.gz").read_bytes()[:10]
    assert header[4:8] == b"\x00\x00\x00\x00"  # MTIME is zero
    assert header[3] & 0x08 == 0  # FNAME flag not set


def test_empty_repo_builds_empty_release(repo, tmp_path):
    manifest = build(repo, tmp_path / "dist")
    assert manifest["places"]["count"] == 0
    assert manifest["reviews"]["count"] == 0


def test_release_tag_and_repository_can_be_set(repo, tmp_path):
    manifest = build_release(
        repo, tmp_path / "dist", VERSION, GENERATED, release="data-test", repository="someone/fork"
    )
    assert manifest["release"] == "data-test"
    assert manifest["places"]["url"] == (
        "https://github.com/someone/fork/releases/download/data-test/places.ndjson.gz"
    )


def test_release_leaves_out_hidden_and_blocked_reviews(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    place_id = sorted(p.stem for p in (repo / "places").rglob("*.json"))[0]
    add_review(repo, place_id, "rev_01JBX0000000000000000000AA", visited_nearby=True)
    add_review(repo, place_id, "rev_01JBX0000000000000000000AB", hidden="reported")
    add_review(repo, place_id, "rev_01JBX0000000000000000000AC", contributor="ctr_ffffffffffffffff")
    blocked = repo / "moderation" / "blocked_contributors.json"
    blocked.parent.mkdir()
    blocked.write_text(json.dumps({"contributors": [
        {"contributor": "ctr_ffffffffffffffff", "added": "2026-11-02", "reason": "spam_ad"},
    ]}), encoding="utf-8")

    manifest = build(repo, tmp_path / "dist")

    lines = gzip.decompress((tmp_path / "dist" / "reviews.ndjson.gz").read_bytes()).decode("utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == ["rev_01JBX0000000000000000000AA"]
    assert json.loads(lines[0])["contributor"] == "ctr_0123456789abcdef"
    assert json.loads(lines[0])["visited_nearby"] is True
    assert manifest["reviews"]["count"] == 1


def test_release_leaves_out_held_and_hidden_new_places(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    osm_count = len(list((repo / "places").rglob("*.json")))
    for n, standing in enumerate(["shown", "confirmed", "held", "hidden"]):
        place_id = f"ocdb_01JC000000000000000000000{n}"
        rec = {
            "id": place_id, "name": None, "kind": "free_camp", "group": "overnight",
            "location": {"lat": -35.1, "lon": 149.2 + n}, "osm": None, "facts": {}, "status": "open",
            "rating": None, "standing": standing, "fact_sources": {"location": "feedback"},
            "fact_dates": {"location": "2026-10-30T01:00:00Z"}, "updated": "2026-10-30T01:00:00Z",
        }
        path = place_path(repo, place_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_record(rec), encoding="utf-8", newline="\n")

    manifest = build(repo, tmp_path / "dist")

    lines = gzip.decompress((tmp_path / "dist" / "places.ndjson.gz").read_bytes()).decode("utf-8").splitlines()
    standings = sorted(json.loads(line)["standing"] for line in lines if "standing" in json.loads(line))
    assert standings == ["confirmed", "shown"]
    assert manifest["places"]["count"] == osm_count + 2
    assert manifest["format_version"] == 13


def test_release_carries_overture_values_and_candidates(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    filled_path = sorted((repo / "places").rglob("*.json"))[0]
    filled = json.loads(filled_path.read_text(encoding="utf-8"))
    filled["facts"]["phone"] = "+61 2 5550 0100"
    filled["fact_sources"]["phone"] = "overture"
    filled["fact_dates"] = {"phone": "2026-10-30T00:00:00Z"}
    filled["updated"] = "2026-10-30T00:00:00Z"
    filled_path.write_text(dump_record(filled), encoding="utf-8", newline="\n")
    candidate = {
        "id": "ocdb_01JC0000000000000000000V01", "name": "Riverbend Holiday Park", "kind": "caravan_park",
        "group": "overnight", "location": {"lat": -35.1, "lon": 149.2}, "osm": None, "facts": {},
        "status": "open", "rating": None, "standing": "shown",
        "fact_sources": {"name": "overture", "location": "overture"},
        "fact_dates": {"name": "2026-10-30T00:00:00Z", "location": "2026-10-30T00:00:00Z"},
        "updated": "2026-10-30T00:00:00Z",
    }
    path = place_path(repo, candidate["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_record(candidate), encoding="utf-8", newline="\n")
    assert validate_repo(repo) == []

    manifest = build(repo, tmp_path / "dist")

    lines = gzip.decompress((tmp_path / "dist" / "places.ndjson.gz").read_bytes()).decode("utf-8").splitlines()
    released = {r["id"]: r for r in map(json.loads, lines)}
    assert released[filled["id"]]["fact_sources"]["phone"] == "overture"
    assert released[candidate["id"]]["fact_sources"] == {"name": "overture", "location": "overture"}
    assert released[candidate["id"]]["standing"] == "shown"
    assert (manifest["format_version"], manifest["format_minor"]) == (13, 8)


def test_commons_lines_are_released_matches_only(tmp_path, v1_osm):
    repo = tmp_path / "repo"
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    place_ids = sorted(p.stem for p in (repo / "places").rglob("*.json"))
    files = [{"file": "A.jpg", "match": "name"}]
    (repo / "commons").mkdir()
    (repo / "commons" / "matches.ndjson").write_text(
        json.dumps({"place": place_ids[1], "checked": "2026-11-04", "files": files}) + "\n"
        + json.dumps({"place": place_ids[0], "checked": "2026-11-04", "files": []}) + "\n"
        + json.dumps({"place": "ocdb_not_released", "checked": "2026-11-04", "files": files}) + "\n",
        encoding="utf-8",
    )
    manifest = build(repo, tmp_path / "dist")
    lines = gzip.decompress((tmp_path / "dist" / "commons.ndjson.gz").read_bytes()).decode("utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [{"place": place_ids[1], "files": files}]
    assert manifest["commons"]["count"] == 1
    assert manifest["commons"]["url"].endswith("/commons.ndjson.gz")


def test_commons_pairs_on_the_do_not_match_list_are_left_out(tmp_path, v1_osm):
    repo = tmp_path / "repo"
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    place_ids = sorted(p.stem for p in (repo / "places").rglob("*.json"))
    (repo / "commons").mkdir()
    (repo / "commons" / "matches.ndjson").write_text(
        json.dumps({"place": place_ids[0], "checked": "2026-11-04", "files": [{"file": "Wrong.jpg"}, {"file": "Right.jpg"}]}) + "\n"
        + json.dumps({"place": place_ids[1], "checked": "2026-11-04", "files": [{"file": "Wrong.jpg"}]}) + "\n",
        encoding="utf-8",
    )
    (repo / "moderation").mkdir(exist_ok=True)
    (repo / "moderation" / "commons-do-not-match.json").write_text(dump_record({"pairs": [
        {"place": place_ids[0], "file": "Wrong.jpg", "added": "2026-11-05", "source": "reviewer"},
    ]}), encoding="utf-8")
    build(repo, tmp_path / "dist")
    lines = gzip.decompress((tmp_path / "dist" / "commons.ndjson.gz").read_bytes()).decode("utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [
        {"place": place_ids[0], "files": [{"file": "Right.jpg"}]},
        {"place": place_ids[1], "files": [{"file": "Wrong.jpg"}]},
    ]


# The Swift and Kotlin types are generated with quicktype-core through node.
# Without node or `npm ci` in tools/types, the tests that need them skip
# locally. CI sets REQUIRE_NODE=1, which makes that a failure instead.
if not generator_ready() and os.environ.get("REQUIRE_NODE") == "1":
    raise RuntimeError("REQUIRE_NODE=1 but node or tools/types/node_modules is missing: run npm ci --ignore-scripts there")
needs_generator = pytest.mark.skipif(
    not generator_ready(), reason="needs node and `npm ci --ignore-scripts` in tools/types (quicktype-core)"
)


def full_release(repo, v1_osm, out):
    """A release directory as the workflow has it before generating the types."""
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    build(repo, out)
    database.build(out)


@needs_generator
def test_release_attaches_the_swift_and_kotlin_types(repo, v1_osm, tmp_path, capsys):
    out = tmp_path / "dist"
    full_release(repo, v1_osm, out)
    manifest = (out / "manifest.json").read_bytes()
    assert write_types(out) == [SWIFT_FILE, KOTLIN_FILE]

    names = [path.name for path in release_assets(out)]
    assert SWIFT_FILE in names and KOTLIN_FILE in names
    assert CONNECTING_SCHEMA_FILE in names and set(SCHEMA_FILES) <= set(names)
    assert names[:6] == [
        "manifest.json", "places.ndjson.gz", "reviews.ndjson.gz", "merged.ndjson.gz",
        "commons.ndjson.gz", "ocdb.sqlite.gz",
    ]
    assert "place-index.ndjson.gz" not in names
    assert len(names) == len(set(names))
    # Generating the types leaves the manifest as it was.
    assert (out / "manifest.json").read_bytes() == manifest

    swift = (out / SWIFT_FILE).read_text(encoding="utf-8")
    assert "public struct Place: Codable" in swift
    assert "public let kind: String" in swift
    # A closed enum would refuse a whole record over a source it does not know.
    assert "public let factSources: [String: String]" in swift
    kotlin = (out / KOTLIN_FILE).read_text(encoding="utf-8")
    assert "package io.github.opencampingdb" in kotlin
    assert "@Serializable\ndata class Place" in kotlin
    assert "val kind: String" in kotlin
    assert "val factSources: Map<String, String>" in kotlin
    # A field mixing true, false and a string is untyped in Kotlin, which quicktype
    # cannot otherwise decode.
    assert "val fee: JsonElement? = null" in kotlin

    assert main(["--list-assets", str(out)]) == 0
    assert capsys.readouterr().out.splitlines() == [str(path) for path in release_assets(out)]


@needs_generator
def test_generated_types_are_byte_identical_on_rerun(repo, v1_osm, tmp_path):
    full_release(repo, v1_osm, tmp_path / "a")
    full_release(repo, v1_osm, tmp_path / "b")
    write_types(tmp_path / "a")
    write_types(tmp_path / "b")
    for name in (SWIFT_FILE, KOTLIN_FILE):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_release_goes_without_the_types_when_they_could_not_be_generated(repo, v1_osm, tmp_path, capsys):
    out = tmp_path / "dist"
    full_release(repo, v1_osm, out)
    names = [path.name for path in release_assets(out)]
    assert SWIFT_FILE not in names and KOTLIN_FILE not in names
    assert names[:6] == [
        "manifest.json", "places.ndjson.gz", "reviews.ndjson.gz", "merged.ndjson.gz",
        "commons.ndjson.gz", "ocdb.sqlite.gz",
    ]
    assert CONNECTING_SCHEMA_FILE in names and set(SCHEMA_FILES) <= set(names)
    assert main(["--list-assets", str(out)]) == 0
    printed = capsys.readouterr()
    assert printed.out.splitlines() == [str(out / name) for name in names]
    assert "warning" in printed.err and SWIFT_FILE in printed.err and KOTLIN_FILE in printed.err


def test_release_leaves_out_partial_types(repo, v1_osm, tmp_path, capsys):
    out = tmp_path / "dist"
    full_release(repo, v1_osm, out)
    (out / SWIFT_FILE).write_text("public struct Place: Codable {}\n", encoding="utf-8")
    (out / KOTLIN_FILE).write_text("", encoding="utf-8")
    names = [path.name for path in release_assets(out)]
    assert SWIFT_FILE not in names and KOTLIN_FILE not in names
    assert main(["--list-assets", str(out)]) == 0
    err = capsys.readouterr().err
    assert KOTLIN_FILE in err and SWIFT_FILE not in err


def test_release_assets_still_refuses_a_release_without_a_required_file(repo, v1_osm, tmp_path, capsys):
    out = tmp_path / "dist"
    full_release(repo, v1_osm, out)
    (out / CONNECTING_SCHEMA_FILE).unlink()
    (out / "ocdb.sqlite.gz").unlink()
    with pytest.raises(FileNotFoundError, match=f"ocdb.sqlite.gz, {CONNECTING_SCHEMA_FILE}"):
        release_assets(out)
    assert main(["--list-assets", str(out)]) == 1
    assert CONNECTING_SCHEMA_FILE in capsys.readouterr().err


def test_write_types_without_node_says_how_to_install(monkeypatch, tmp_path):
    monkeypatch.setenv("TYPES_NODE", "no-such-node-binary")
    with pytest.raises(RuntimeError, match="npm ci --ignore-scripts in tools/types"):
        write_types(tmp_path)


def fake_generator(monkeypatch, tmp_path, body):
    """Points write_types at a shell script standing in for node and tools/types/generate.mjs.

    The script gets the same arguments node would: the script path, the schema,
    the Swift file and the Kotlin file ($1 to $4).
    """
    node = tmp_path / "fake-node"
    node.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    node.chmod(0o755)
    monkeypatch.setenv("TYPES_NODE", str(node))
    monkeypatch.setattr("pipeline.connecting.generator_ready", lambda: True)


@pytest.mark.parametrize(
    "body",
    [
        # Stops half way through the Swift file.
        'printf "public struct Place: Cod" > "$3"\nexit 1\n',
        # Writes the Swift file and an empty Kotlin file, and exits 0.
        'printf "public struct Place: Codable {}\\n" > "$3"\n: > "$4"\n',
        # Writes both, then fails.
        'printf "swift\\n" > "$3"\nprintf "kotlin\\n" > "$4"\nexit 3\n',
    ],
)
def test_write_types_leaves_no_type_file_when_generation_fails(monkeypatch, tmp_path, body):
    out = tmp_path / "dist"
    out.mkdir()
    (out / CONNECTING_SCHEMA_FILE).write_text("{}\n", encoding="utf-8")
    # Files from an earlier run are removed too, so they cannot be attached with a newer schema.
    (out / SWIFT_FILE).write_text("old swift\n", encoding="utf-8")
    (out / KOTLIN_FILE).write_text("old kotlin\n", encoding="utf-8")
    fake_generator(monkeypatch, tmp_path, body)

    with pytest.raises(RuntimeError):
        write_types(out)
    assert sorted(path.name for path in out.iterdir()) == [CONNECTING_SCHEMA_FILE]


def test_write_types_renames_both_files_only_on_success(monkeypatch, tmp_path):
    out = tmp_path / "dist"
    out.mkdir()
    (out / CONNECTING_SCHEMA_FILE).write_text("{}\n", encoding="utf-8")
    fake_generator(
        monkeypatch, tmp_path,
        # Each file is written somewhere other than its final name.
        'case "$3" in */OpenCampingDBPlace.swift) exit 9;; esac\n'
        'case "$4" in */OpenCampingDBPlace.kt) exit 9;; esac\n'
        'printf "swift\\n" > "$3"\nprintf "kotlin\\n" > "$4"\n',
    )

    assert write_types(out) == [SWIFT_FILE, KOTLIN_FILE]
    assert sorted(path.name for path in out.iterdir()) == sorted([CONNECTING_SCHEMA_FILE, SWIFT_FILE, KOTLIN_FILE])
    assert (out / SWIFT_FILE).read_text(encoding="utf-8") == "swift\n"
    assert (out / KOTLIN_FILE).read_text(encoding="utf-8") == "kotlin\n"
