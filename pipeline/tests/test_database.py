"""Tests for pipeline.database: the release's SQLite database and its changesets."""

import gzip
import hashlib
import json
import shutil

import apsw
import pytest

from pipeline import database, moderate
from pipeline.common import dump_line
from pipeline.extract import extract_file
from pipeline.localities import LOCALITIES_FILE, write_localities
from pipeline.release import build_release
from pipeline.sync import sync
from pipeline.tests.test_release import add_review

FIRST = "20261030T160000Z-abc1234"
SECOND = "20261031T020000Z-def5678"
THIRD = "20261031T090000Z-0a1b2c3"


def place_ids(repo):
    return sorted(p.stem for p in (repo / "places").rglob("*.json"))


def add_commons(repo, place_id):
    match = {
        "checked": "2026-10-20",
        "place": place_id,
        "rules": 2,
        "files": [{
            "file": "Creek camp.jpg",
            "width": 4000,
            "height": 3000,
            "thumb": "https://upload.wikimedia.org/thumb/960.jpg",
            "full": "https://upload.wikimedia.org/thumb/1920.jpg",
            "page": "https://commons.wikimedia.org/wiki/File:Creek_camp.jpg",
            "licence": "CC0",
            "match": "name",
            "distance_m": 40,
        }],
    }
    (repo / "commons").mkdir(exist_ok=True)
    with open(repo / "commons" / "matches.ndjson", "a", encoding="utf-8", newline="\n") as f:
        f.write(dump_line(match) + "\n")


@pytest.fixture
def releases(repo, v1_osm, v2_osm, tmp_path):
    """Two release folders built by pipeline.release: the first from v1, the second from v2 with a review and a photo."""
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    first = tmp_path / "first"
    build_release(repo, first, data_version=FIRST, generated="2026-10-30T16:00:00Z")

    sync(repo, extract_file(v2_osm), now="2026-10-31T01:00:00Z")
    ids = place_ids(repo)
    add_review(repo, ids[0], "rev_01JBX0000000000000000000AA")
    add_commons(repo, ids[0])
    second = tmp_path / "second"
    build_release(repo, second, data_version=SECOND, generated="2026-10-31T02:00:00Z")
    return first, second


def unpack(folder, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(gzip.decompress((folder / database.DATABASE_FILE).read_bytes()))
    return path


def rows(db_path):
    con = apsw.Connection(str(db_path), flags=apsw.SQLITE_OPEN_READONLY)
    try:
        return {
            table: con.execute(f'SELECT * FROM "{table}" ORDER BY {key}').fetchall()
            for table, key in database.TABLES.items()
        }
    finally:
        con.close()


def test_changeset_applied_to_the_first_database_gives_exactly_the_second(releases, tmp_path):
    first, second = releases
    database.build(first)
    manifest = database.build(second, previous=[first])

    [entry] = manifest["changesets"]
    changeset = gzip.decompress((second / entry["file"]).read_bytes())
    old = unpack(first, tmp_path, "old.sqlite")
    new = unpack(second, tmp_path, "new.sqlite")
    assert rows(old) != rows(new)

    con = apsw.Connection(str(old))
    # No conflict handler: sqlite3changeset_apply aborts on any conflict.
    apsw.Changeset.apply(changeset, con)
    con.close()

    assert rows(old) == rows(new)
    assert rows(new)["release"][0][1] == SECOND
    assert len(rows(new)["reviews"]) == 1
    assert len(rows(new)["commons"]) == 1


def test_manifest_lists_the_database_and_changeset(releases):
    first, second = releases
    database.build(first)
    manifest = database.build(second, previous=[first])
    assert manifest == json.loads((second / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["layout_version"] == database.LAYOUT_VERSION == 4
    packed = (second / "ocdb.sqlite.gz").read_bytes()
    assert manifest["database"] == {
        "file": "ocdb.sqlite.gz",
        "url": "https://github.com/opencampingdb/data/releases/download/data-20261031T020000Z/ocdb.sqlite.gz",
        "sha256": hashlib.sha256(packed).hexdigest(),
        "bytes": len(packed),
        "unpacked_bytes": len(gzip.decompress(packed)),
    }
    name = f"changeset-{FIRST}.bin.gz"
    changeset = (second / name).read_bytes()
    assert manifest["changesets"] == [{
        "file": name,
        "url": f"https://github.com/opencampingdb/data/releases/download/data-20261031T020000Z/{name}",
        "sha256": hashlib.sha256(changeset).hexdigest(),
        "bytes": len(changeset),
        "unpacked_bytes": len(gzip.decompress(changeset)),
        "from": FIRST,
        "to": SECOND,
        "day": False,
    }]
    # The release files pipeline.release listed are still there, unchanged.
    assert manifest["places"]["sha256"] == hashlib.sha256((second / "places.ndjson.gz").read_bytes()).hexdigest()


def test_database_tables_hold_the_release(releases, tmp_path):
    first, second = releases
    database.build(second)
    db = rows(unpack(second, tmp_path, "new.sqlite"))
    with gzip.open(second / "places.ndjson.gz", "rt", encoding="utf-8") as f:
        lines = [line.rstrip("\n") for line in f]
    assert [row[-1] for row in db["places"]] == lines
    place = json.loads(lines[0])
    assert db["places"][0][:7] == (
        place["id"], place["name"], place["kind"], place["group"],
        place["location"]["lat"], place["location"]["lon"], place["status"],
    )
    # The fixture places are in the Grampians.
    assert {row[7] for row in db["places"]} == {"VIC"}
    manifest = json.loads((second / "manifest.json").read_text(encoding="utf-8"))
    assert db["release"] == [(
        1, SECOND, "data-20261031T020000Z", "2026-10-31T02:00:00Z",
        manifest["format_version"], manifest["format_minor"], 4,
        "ODbL-1.0", "© OpenStreetMap contributors, Open Camping DB",
    )]
    con = apsw.Connection(str(tmp_path / "new.sqlite"))
    assert con.execute("PRAGMA user_version").get == 4
    assert con.execute("PRAGMA page_size").get == 4096
    indexes = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}
    assert indexes == {
        "places_kind", "places_group", "places_state", "places_lat_lon", "reviews_place",
        "localities_state", "localities_lga",
    }
    # No localities file in the repository: the table is there and empty.
    assert db["localities"] == []


def search(db_path, query, *params):
    con = apsw.Connection(str(db_path), flags=apsw.SQLITE_OPEN_READONLY)
    try:
        return con.execute(query, params).fetchall()
    finally:
        con.close()


def match(db_path, text):
    """The ids of the places a full-text search for text finds, best first."""
    return [row[0] for row in search(
        db_path, "SELECT id FROM places_search WHERE places_search MATCH ? ORDER BY rank, id", text,
    )]


# The bounding-box query docs/connecting/sqlite-and-changesets.md gives: the
# grid rows of the box, each row's run of cells on the places_cells B-tree,
# then the exact box on places.
BOX = """
WITH RECURSIVE box(south, west, north, east) AS (SELECT ?, ?, ?, ?),
rows(row) AS (
    SELECT CAST((south + 90) * 10 AS INTEGER) FROM box
    UNION ALL
    SELECT row + 1 FROM rows, box WHERE row < CAST((north + 90) * 10 AS INTEGER)
)
SELECT p.id FROM rows, box
JOIN places_cells c ON c.cell BETWEEN row * 3600 + CAST((west + 180) * 10 AS INTEGER)
                                  AND row * 3600 + CAST((east + 180) * 10 AS INTEGER)
JOIN places p ON p.id = c.place
WHERE p.lat BETWEEN south AND north AND p.lon BETWEEN west AND east
ORDER BY p.id
"""


def in_box(db_path, south, west, north, east):
    """The ids of the places in a bounding box, by the query the SQLite docs page gives."""
    return [row[0] for row in search(db_path, BOX, south, west, north, east)]


def edit_places(folder, change):
    """Rewrite the places file of a release folder, passing each record through change."""
    path = folder / "places.ndjson.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
        for record in records:
            f.write(dump_line(change(record)) + "\n")


def all_rows(db_path):
    """Every row of every ordinary table, FTS5's shadow tables among them, by table name."""
    con = apsw.Connection(str(db_path), flags=apsw.SQLITE_OPEN_READONLY)
    try:
        names = [row[0] for row in con.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND sql NOT LIKE 'CREATE VIRTUAL%' ORDER BY name"
        )]
        return {name: sorted(con.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr) for name in names}
    finally:
        con.close()


def test_search_finds_a_place_by_its_name(releases, tmp_path):
    _, second = releases
    database.build(second)
    db = unpack(second, tmp_path, "new.sqlite")
    [(creek,)] = search(db, "SELECT id FROM places WHERE name = 'Fixture Creek Bush Camp'")
    assert match(db, "bush") == [creek]
    assert match(db, "bush camp") == [creek]
    assert match(db, "name: bus*") == [creek]
    assert creek in match(db, "fixture")
    assert match(db, "nowhere") == []
    # Every place has one row in each search table, and no other row is there.
    places = search(db, "SELECT id FROM places ORDER BY id")
    assert search(db, "SELECT id FROM places_search ORDER BY id") == places
    assert search(db, "SELECT place FROM places_cells ORDER BY place") == places


def test_search_covers_label_town_and_description(releases, tmp_path):
    _, second = releases
    first_id = None

    def change(record):
        nonlocal first_id
        if first_id is None:
            first_id = record["id"]
            record["label"] = {"text": "Campground by Example Creek", "from": "nearest_waterway"}
            record.setdefault("facts", {})["locality"] = {
                "name": "Exampletown", "osm_id": 30, "type": "town", "distance_m": 4200,
            }
            record["description"] = "Shady sites beside the water, with a café."
        return record

    edit_places(second, change)
    out = tmp_path / "described.sqlite"
    database.build_database(second, out)
    assert match(out, "label: example") == [first_id]
    assert match(out, "town: exampletown") == [first_id]
    assert match(out, "description: shady") == [first_id]
    # Accents are folded, so cafe finds café.
    assert match(out, "cafe") == [first_id]
    assert search(out, "SELECT label, town, description FROM places_search WHERE id = ?", first_id) == [
        ("Campground by Example Creek", "Exampletown", "Shady sites beside the water, with a café."),
    ]


def test_a_bounding_box_finds_the_places_inside_it(releases, tmp_path):
    _, second = releases
    database.build(second)
    db = unpack(second, tmp_path, "new.sqlite")
    places = search(db, "SELECT id, lat, lon FROM places ORDER BY id")
    assert len(places) > 2
    # The query runs on the places_cells key, not a scan of places.
    plan = " ".join(str(row) for row in search(db, "EXPLAIN QUERY PLAN " + BOX, -38, 142, -37, 143))
    assert "SEARCH c USING PRIMARY KEY (cell>? AND cell<?)" in plan
    assert "SCAN p" not in plan
    # A small box around one place.
    pid, lat, lon = places[0]
    near = sorted(p[0] for p in places if abs(p[1] - lat) <= 0.0001 and abs(p[2] - lon) <= 0.0001)
    assert pid in near
    assert in_box(db, lat - 0.0001, lon - 0.0001, lat + 0.0001, lon + 0.0001) == near
    # A box around every place finds all of them, and one far away finds none.
    south, north = min(p[1] for p in places), max(p[1] for p in places)
    west, east = min(p[2] for p in places), max(p[2] for p in places)
    assert in_box(db, south, west, north, east) == [p[0] for p in places]
    assert in_box(db, -12.5, 130.8, -12.4, 130.9) == []
    # Boxes cut through the places match a plain filter on lat and lon.
    for cut_lat in (south + (north - south) / 3, (south + north) / 2):
        for cut_lon in (west + (east - west) / 3, (west + east) / 2):
            expected = [p[0] for p in places if p[1] <= cut_lat and p[2] >= cut_lon]
            assert in_box(db, south - 1, cut_lon, cut_lat, east + 1) == expected
    # Each place's cell is the one the query works out from its own lat and lon.
    assert search(db, "SELECT count(*) FROM places p JOIN places_cells c ON c.place = p.id"
                      " WHERE c.cell != CAST((p.lat + 90) * 10 AS INTEGER) * 3600 + CAST((p.lon + 180) * 10 AS INTEGER)") == [(0,)]


def test_a_changeset_gives_every_table_of_the_next_release_and_its_search_answers(releases, tmp_path):
    first, second = releases
    database.build(first)
    database.build(second, previous=[first])
    old = unpack(first, tmp_path, "old.sqlite")
    new = unpack(second, tmp_path, "new.sqlite")
    assert match(old, "bush") == []
    assert all_rows(old) != all_rows(new)

    # An app's connection that searched before the changeset, applied on a connection of its own.
    reader = apsw.Connection(str(old))
    assert reader.execute("SELECT count(*) FROM places_search WHERE places_search MATCH 'bush'").get == 0
    [entry] = json.loads((second / "manifest.json").read_text(encoding="utf-8"))["changesets"]
    con = apsw.Connection(str(old))
    apsw.Changeset.apply(gzip.decompress((second / entry["file"]).read_bytes()), con)
    con.close()
    assert reader.execute("SELECT count(*) FROM places_search WHERE places_search MATCH 'bush'").get == 1
    reader.execute("INSERT INTO places_search (places_search) VALUES ('integrity-check')")
    assert reader.execute("PRAGMA integrity_check").get == "ok"
    reader.close()

    # Every ordinary table, FTS5's shadow tables among them, holds exactly the second release's rows.
    assert all_rows(old) == all_rows(new)
    assert {"places_search_data", "places_search_idx", "places_search_content",
            "places_search_docsize", "places_search_config", "places_cells"} <= set(all_rows(new))
    for text in ("bush", "fixture", "caravan", "camp*", "rest"):
        assert match(old, text) == match(new, text)
    assert match(old, "bush") != []


def test_an_sqlite_without_fts5_applies_the_changeset_as_plain_tables(releases, tmp_path):
    first, second = releases
    database.build(first)
    database.build(second, previous=[first])
    old = unpack(first, tmp_path, "old.sqlite")
    new = unpack(second, tmp_path, "new.sqlite")
    # Name a module no SQLite has, as an SQLite built without FTS5 sees places_search.
    con = apsw.Connection(str(old))
    con.execute("PRAGMA writable_schema = ON")
    con.execute("UPDATE sqlite_schema SET sql = replace(sql, 'USING fts5(', 'USING missing(') WHERE name = 'places_search'")
    con.close()
    con = apsw.Connection(str(old))
    with pytest.raises(apsw.SQLError, match="no such module"):
        con.execute("SELECT * FROM places_search").fetchall()
    [entry] = json.loads((second / "manifest.json").read_text(encoding="utf-8"))["changesets"]
    apsw.Changeset.apply(gzip.decompress((second / entry["file"]).read_bytes()), con)
    con.close()
    assert all_rows(old) == all_rows(new)
    assert in_box(old, -90, -180, 90, 180) == in_box(new, -90, -180, 90, 180) != []


def test_a_changed_place_changes_one_segment_of_the_index(releases, tmp_path):
    _, second = releases
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    database.build_database(second, a)
    renamed = None

    def change(record):
        nonlocal renamed
        if renamed is None and record.get("name"):
            renamed = record["id"]
            record["name"] = "Example Renamed Camp"
        return record

    edit_places(second, change)
    database.build_database(second, b)
    assert match(b, "renamed") == [renamed]
    before, after = all_rows(a), all_rows(b)
    # The other places keep their rowids, and the index's other segments are untouched.
    assert [row for row in before["places_search_content"] if row[1] != renamed] == \
        [row for row in after["places_search_content"] if row[1] != renamed]
    # A places_search_data row of a segment has the segment id above bit 37;
    # rows 1 and 10 are the index's averages and structure.
    segments = {row[0] >> 37 for row in before["places_search_data"] if row[0] >> 37}
    changed = {row[0] >> 37 for row in set(before["places_search_data"]) ^ set(after["places_search_data"]) if row[0] >> 37}
    assert len(segments) > 1
    assert len(changed) == 1


def search_database(path, numbers):
    """A database of places p<n> named "common word<n>", each in FTS5 group n, filled as the build fills it."""
    con = apsw.Connection(str(path))
    con.execute(database.SCHEMA)
    con.executemany(
        "INSERT INTO places VALUES (?, ?, 'campsite', 'overnight', -37.0, 142.0, 'open', NULL, NULL, NULL, NULL, '2026-12-01', '{}')",
        [(f"p{n:02d}", f"common word{n}") for n in numbers],
    )
    database.fill_search(con)
    con.close()


def test_a_reader_open_before_a_changeset_that_moves_segments_sees_the_new_index(tmp_path, monkeypatch):
    # Group n holds place p<n>. The new database fills groups 0 to 9 below the
    # old database's 10 to 20, so every old segment moves to a new segment id.
    monkeypatch.setattr(database, "search_rowids", lambda ids: {place: int(place[1:]) for place in ids})
    old, new = tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    search_database(old, range(10, 21))
    search_database(new, range(0, 21))
    changeset = database.make_changeset(old, new)

    reader = apsw.Connection(str(old))
    count = "SELECT count(*) FROM places_search WHERE places_search MATCH ?"
    assert reader.execute(count, ("common",)).get == 11
    con = apsw.Connection(str(old))
    apsw.Changeset.apply(changeset, con)
    con.close()
    assert reader.execute(count, ("common",)).get == 21
    assert reader.execute(count, ("word20",)).get == 1
    assert reader.execute(count, ("word5",)).get == 1
    reader.execute("INSERT INTO places_search (places_search) VALUES ('integrity-check')")
    reader.close()
    assert all_rows(old) == all_rows(new)


def test_each_group_is_one_segment_however_much_text_it_holds(tmp_path, monkeypatch):
    # Past FTS5's default in-memory table of about 1 MB, a group would be
    # flushed as several segments, moving every later group's segment id.
    monkeypatch.setattr(database, "search_rowids", lambda ids: {place: n * database.SEARCH_SEGMENTS for n, place in enumerate(sorted(ids))})
    path = tmp_path / "long.sqlite"
    con = apsw.Connection(str(path))
    con.execute(database.SCHEMA)
    con.executemany(
        "INSERT INTO places VALUES (?, ?, 'campsite', 'overnight', -37.0, 142.0, 'open', NULL, NULL, NULL, NULL, '2026-12-01', ?)",
        [(f"p{n:04d}", f"place {n}", json.dumps({"description": " ".join(f"w{n}x{k}" for k in range(150))}))
         for n in range(1500)],
    )
    database.fill_search(con)
    assert con.execute("SELECT count(DISTINCT id >> 37) FROM places_search_data WHERE id >> 37 > 0").get == 1
    con.close()


def test_search_rowids_are_stable_and_unique(monkeypatch):
    ids = [f"pl_{n:04d}" for n in range(500)]
    rowids = database.search_rowids(ids)
    assert database.search_rowids(list(reversed(ids))) == rowids
    assert database.search_rowids(ids[:10])["pl_0003"] == rowids["pl_0003"]
    # In a space this small most ids collide, and each still gets its own rowid.
    monkeypatch.setattr(database, "SEARCH_ROWID_BITS", 8)
    small = database.search_rowids(ids[:200])
    assert len(set(small.values())) == 200
    assert all(0 <= rowid < 256 for rowid in small.values())


def test_a_changeset_that_leaves_the_index_wrong_never_ships(releases, monkeypatch):
    first, second = releases
    database.build(first)
    applied = database.apply_changeset

    def without_one_document(db_path, changeset):
        applied(db_path, changeset)
        con = apsw.Connection(str(db_path))
        con.execute("DELETE FROM places_search_docsize WHERE id = (SELECT min(id) FROM places_search_docsize)")
        con.close()

    monkeypatch.setattr(database, "apply_changeset", without_one_document)
    with pytest.raises(database.ChangesetError, match="places_search_docsize"):
        database.build(second, previous=[first])
    assert not list(second.glob("changeset-*"))


def test_localities_table_holds_the_localities_file(releases, tmp_path):
    _, second = releases
    towns = [
        {"osm_id": 30, "name": "Example Town", "type": "town", "lat": -37.15, "lon": 142.52, "population": 1200,
         "lga": {"name": "Example Shire", "osm_id": 900}},
        {"osm_id": 7, "name": "Example Village", "type": "village", "lat": -37.3, "lon": 142.6},
        {"osm_id": 12, "name": "Offshore Village", "type": "village", "lat": -50.0, "lon": 100.0},
    ]
    out = tmp_path / "with-localities.sqlite"
    database.build_database(second, out, localities=towns)
    assert rows(out)["localities"] == [
        (7, "Example Village", "village", "VIC", None, -37.3, 142.6, None),
        # Outside every state outline, so no state.
        (12, "Offshore Village", "village", None, None, -50.0, 100.0, None),
        (30, "Example Town", "town", "VIC", "Example Shire", -37.15, 142.52, 1200),
    ]


def test_build_reads_the_localities_file_from_the_root(repo, releases, tmp_path):
    _, second = releases
    write_localities(repo / LOCALITIES_FILE, [{"osm_id": 5, "name": "Example Town", "type": "town", "lat": -37.15, "lon": 142.52}])
    assert database.main(["--release-dir", str(second), "--root", str(repo)]) == 0
    db = rows(unpack(second, tmp_path, "rooted.sqlite"))
    assert db["localities"] == [(5, "Example Town", "town", "VIC", None, -37.15, 142.52, None)]


def test_no_changeset_across_a_layout_change(releases, monkeypatch):
    first, second = releases
    database.build(first)
    monkeypatch.setattr(database, "LAYOUT_VERSION", 5)
    manifest = database.build(second, previous=[first])
    assert manifest["layout_version"] == 5
    assert manifest["changesets"] == []
    assert not list(second.glob("changeset-*"))


def test_no_changeset_without_a_previous_database(releases):
    first, second = releases
    # The first release was published before releases carried a database.
    manifest = database.build(second, previous=[first])
    assert manifest["changesets"] == []
    assert not list(second.glob("changeset-*"))


def test_a_previous_database_that_does_not_match_its_manifest_fails(releases):
    first, second = releases
    database.build(first)
    packed = bytearray((first / "ocdb.sqlite.gz").read_bytes())
    packed[-9] ^= 0xFF
    (first / "ocdb.sqlite.gz").write_bytes(bytes(packed))
    with pytest.raises(database.ChangesetError):
        database.build(second, previous=[first])


def test_a_changeset_that_does_not_give_this_release_never_ships(releases, monkeypatch):
    first, second = releases
    database.build(first)
    # An empty changeset applies cleanly but leaves the first release's rows.
    monkeypatch.setattr(database, "make_changeset", lambda old, new: b"")
    with pytest.raises(database.ChangesetError):
        database.build(second, previous=[first])
    assert not list(second.glob("changeset-*"))


def test_build_is_deterministic(releases, tmp_path):
    first, second = releases
    database.build_database(second, tmp_path / "a.sqlite")
    database.build_database(second, tmp_path / "b.sqlite")
    assert (tmp_path / "a.sqlite").read_bytes() == (tmp_path / "b.sqlite").read_bytes()

    database.build(first)
    copy = tmp_path / "second-again"
    shutil.copytree(second, copy)
    one = database.build(second, previous=[first])
    two = database.build(copy, previous=[first])
    assert one["database"]["sha256"] == two["database"]["sha256"]
    assert one["changesets"][0]["sha256"] == two["changesets"][0]["sha256"]


def test_day_changeset_from_the_last_release_of_the_previous_day(releases, repo, tmp_path):
    first, second = releases
    database.build(first)
    database.build(second, previous=[first])
    # A third release later on 31 October: the release before is the second,
    # and the last release of 30 October is the first.
    third = tmp_path / "third"
    build_release(repo, third, data_version=THIRD, generated="2026-10-31T09:00:00Z")
    manifest = database.build(third, previous=[second], day=first)

    made = [entry for entry in manifest["changesets"] if entry["to"] == THIRD]
    assert [(entry["from"], entry["file"], entry["day"]) for entry in made] == [
        (FIRST, "changeset-day-2026-10-30.bin.gz", True),
        (SECOND, f"changeset-{SECOND}.bin.gz", False),
    ]
    assert sorted(p.name for p in third.glob("changeset-*")) == [
        f"changeset-{SECOND}.bin.gz",
        "changeset-day-2026-10-30.bin.gz",
    ]
    old = unpack(first, tmp_path, "old.sqlite")
    con = apsw.Connection(str(old))
    apsw.Changeset.apply(gzip.decompress((third / "changeset-day-2026-10-30.bin.gz").read_bytes()), con)
    con.close()
    assert rows(old) == rows(unpack(third, tmp_path, "third.sqlite"))


def test_no_second_changeset_when_the_release_before_is_the_last_of_the_previous_day(releases):
    first, second = releases
    database.build(first)
    manifest = database.build(second, previous=[first], day=first)
    assert [entry["file"] for entry in manifest["changesets"]] == [f"changeset-{FIRST}.bin.gz"]


def test_day_base_is_the_newest_tag_from_an_earlier_utc_day():
    tags = [
        "data-20261030T090000Z",
        "data-20261030T235900Z",
        "data-20261031T010000Z",
        "data-20261031T080000Z",
        "v1.0",
    ]
    assert database.day_base(tags, THIRD) == "data-20261030T235900Z"
    assert database.day_base(tags[2:], THIRD) is None
    assert database.day_base([], THIRD) is None


def release_folder(repo, tmp_path, n):
    """The nth release of the repo, an hour apart from 1 November, built by pipeline.release."""
    version = f"202611{1 + n // 24:02d}T{n % 24:02d}0000Z-{n:07x}"
    folder = tmp_path / f"r{n}"
    build_release(repo, folder, data_version=version, generated=f"2026-11-{1 + n // 24:02d}T{n % 24:02d}:00:00Z")
    return folder, version


def chain(repo, tmp_path, count, add=None):
    """Build count releases in turn, each from the one before, and return [(folder, version, manifest)]."""
    built = []
    for n in range(count):
        if add:
            add(n)
        folder, version = release_folder(repo, tmp_path, n)
        manifest = database.build(folder, previous=[built[-1][0]] if built else [])
        built.append((folder, version, manifest))
    return built


def path_to(changesets, start, end):
    """The changesets from start to end, found from one manifest's list (breadth first, fewest files)."""
    paths = {start: []}
    frontier = [start]
    while frontier:
        step = []
        for version in frontier:
            for entry in changesets:
                if entry["from"] == version and entry["to"] not in paths:
                    paths[entry["to"]] = paths[version] + [entry]
                    step.append(entry["to"])
        frontier = step
    return paths.get(end)


def test_the_list_carries_forward_and_keeps_the_newest_50_releases(repo, v1_osm, tmp_path, monkeypatch):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    monkeypatch.setattr(database, "CHAIN_RELEASES", 5)
    built = chain(repo, tmp_path, 8)
    versions = [version for _, version, _ in built]
    changesets = built[-1][2]["changesets"]
    # Releases 3 to 7 are the 5 newest with a changeset into them.
    assert [(entry["from"], entry["to"]) for entry in changesets] == [
        (versions[n - 1], versions[n]) for n in range(3, 8)
    ]
    assert changesets == sorted(changesets, key=lambda entry: entry["from"])
    # Each entry points at the release that made it: nothing is uploaded again.
    for entry in changesets:
        tag = "data-" + entry["to"].split("-")[0]
        assert entry["url"] == f"https://github.com/opencampingdb/data/releases/download/{tag}/{entry['file']}"
    assert sorted(p.name for p in built[-1][0].glob("changeset-*")) == [f"changeset-{versions[6]}.bin.gz"]
    assert database.CHAIN_RELEASES == 5
    monkeypatch.undo()
    assert database.CHAIN_RELEASES == 50


def test_a_path_from_three_releases_back_is_found_from_one_manifest(repo, v1_osm, v2_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    ids = place_ids(repo)
    changes = {
        1: lambda: add_review(repo, ids[0], "rev_01JBX0000000000000000000AA"),
        2: lambda: sync(repo, extract_file(v2_osm), now="2026-11-01T01:30:00Z"),
        3: lambda: add_review(repo, ids[1], "rev_01JBX0000000000000000000AB"),
    }
    built = chain(repo, tmp_path, 4, add=lambda n: changes.get(n, lambda: None)())
    (first, start, _), (last, end, manifest) = built[0], built[-1]

    path = path_to(manifest["changesets"], start, end)
    assert [entry["from"] for entry in path] == [version for _, version, _ in built[:3]]
    db = unpack(first, tmp_path, "phone.sqlite")
    folders = {version: folder for folder, version, _ in built}
    con = apsw.Connection(str(db))
    for entry in path:
        packed = (folders[entry["to"]] / entry["file"]).read_bytes()
        assert len(packed) == entry["bytes"]
        assert hashlib.sha256(packed).hexdigest() == entry["sha256"]
        apsw.Changeset.apply(gzip.decompress(packed), con)
    con.close()
    assert rows(db) == rows(unpack(last, tmp_path, "last.sqlite"))


def test_a_layout_change_resets_the_list(repo, v1_osm, tmp_path, monkeypatch):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    built = chain(repo, tmp_path, 3)
    assert len(built[-1][2]["changesets"]) == 2
    monkeypatch.setattr(database, "LAYOUT_VERSION", 5)
    folder, version = release_folder(repo, tmp_path, 3)
    assert database.build(folder, previous=[built[-1][0]])["changesets"] == []
    folder2, version2 = release_folder(repo, tmp_path, 4)
    assert [(e["from"], e["to"]) for e in database.build(folder2, previous=[folder])["changesets"]] == [(version, version2)]


def test_day_changesets_stay_in_the_list_marked_day(releases, repo, tmp_path):
    first, second = releases
    database.build(first)
    database.build(second, previous=[first])
    third = tmp_path / "third"
    build_release(repo, third, data_version=THIRD, generated="2026-10-31T09:00:00Z")
    database.build(third, previous=[second], day=first)
    fourth = tmp_path / "fourth"
    build_release(repo, fourth, data_version="20261031T100000Z-1111111", generated="2026-10-31T10:00:00Z")
    manifest = database.build(fourth, previous=[third])
    assert [(e["from"], e["to"], e["day"]) for e in manifest["changesets"]] == [
        (FIRST, SECOND, False),
        (FIRST, THIRD, True),
        (SECOND, THIRD, False),
        (THIRD, "20261031T100000Z-1111111", False),
    ]


def test_a_changeset_as_large_as_the_database_is_not_listed(releases, monkeypatch, capsys):
    first, second = releases
    database.build(first)
    # A changeset exactly the database's size unpacked: applying it needs as much memory as the whole file.
    monkeypatch.setattr(database, "checked_changeset", lambda old_db, new_db: b"x" * new_db.stat().st_size)
    manifest = database.build(second, previous=[first])
    assert manifest["changesets"] == []
    assert not list(second.glob("changeset-*"))
    assert f"no changeset-{FIRST}.bin.gz" in capsys.readouterr().out


def test_a_changeset_just_under_the_database_is_listed(releases, monkeypatch):
    first, second = releases
    database.build(first)
    monkeypatch.setattr(database, "checked_changeset", lambda old_db, new_db: b"x" * (new_db.stat().st_size - 1))
    manifest = database.build(second, previous=[first])
    assert [entry["unpacked_bytes"] for entry in manifest["changesets"]] == [manifest["database"]["unpacked_bytes"] - 1]


def test_carried_entries_need_unpacked_bytes(repo, v1_osm, tmp_path, capsys):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    built = chain(repo, tmp_path, 3)
    # As a release from before 13.5 listed them.
    tamper(built[-1][0], lambda entries: [{k: v for k, v in entry.items() if k != "unpacked_bytes"} for entry in entries])
    folder, version = release_folder(repo, tmp_path, 3)
    manifest = database.build(folder, previous=[built[-1][0]])
    assert [(e["from"], e["to"]) for e in manifest["changesets"]] == [(built[2][1], version)]
    assert "no unpacked_bytes" in capsys.readouterr().out


def test_a_carried_entry_as_large_as_this_database_is_left_out(repo, v1_osm, tmp_path, capsys):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    built = chain(repo, tmp_path, 3)
    huge = 10**12
    tamper(built[-1][0], lambda entries: [forged(entries[0], unpacked_bytes=huge)] + entries[1:])
    folder, version = release_folder(repo, tmp_path, 3)
    manifest = database.build(folder, previous=[built[-1][0]])
    assert [(e["from"], e["to"]) for e in manifest["changesets"]] == [(built[1][1], built[2][1]), (built[2][1], version)]
    assert all(e["unpacked_bytes"] < manifest["database"]["unpacked_bytes"] for e in manifest["changesets"])
    assert f"not carrying {built[-1][2]['changesets'][0]['file']}: {huge} bytes unpacked" in capsys.readouterr().out


@pytest.mark.parametrize("value", [None, "12", -1, True, 1.5])
def test_carried_entry_problem_refuses_a_bad_unpacked_bytes(releases, value):
    first, second = releases
    database.build(first)
    entry = database.build(second, previous=[first])["changesets"][0]
    assert database.carried_entry_problem(entry, database.DEFAULT_REPOSITORY, SECOND) is None
    assert database.carried_entry_problem({**entry, "unpacked_bytes": value}, database.DEFAULT_REPOSITORY, SECOND) == "no unpacked_bytes"


# ---------------------------------------------------- audit run-2: OCDB-NV-02


def tamper(folder, change):
    """Rewrite only the changesets list of a built release's manifest; its database stays consistent."""
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["changesets"] = change(manifest["changesets"])
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def forged(entry, **changes):
    return {**entry, **changes}


def test_carried_entries_must_be_this_repositorys_release_assets(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    built = chain(repo, tmp_path, 3)
    honest = built[-1][2]["changesets"]
    far = "99991231T235959Z-0000000"
    bad = [
        # Foreign host.
        forged(honest[0], url="https://example.invalid/dummy-changeset.bin.gz"),
        # Far-future "to", so it would never age out.
        forged(honest[0], to=far, url=f"https://github.com/opencampingdb/data/releases/download/data-{far.split('-')[0]}/{honest[0]['file']}"),
        # Own repository, but a release other than the one named by "to".
        forged(honest[1], url=honest[0]["url"].rsplit("/", 1)[0] + "/" + honest[1]["file"]),
        # Another repository on GitHub.
        forged(honest[1], url=honest[1]["url"].replace("opencampingdb/data", "someone/else")),
    ]
    tamper(built[-1][0], lambda entries: entries + bad)
    folder, version = release_folder(repo, tmp_path, 3)
    manifest = database.build(folder, previous=[built[-1][0]])
    urls = [entry["url"] for entry in manifest["changesets"]]
    assert not any("example.invalid" in url or "someone/else" in url for url in urls)
    assert all(entry["to"] != far for entry in manifest["changesets"])
    assert [(e["from"], e["to"]) for e in manifest["changesets"]] == [
        (built[0][1], built[1][1]), (built[1][1], built[2][1]), (built[2][1], version),
    ]
    for entry in manifest["changesets"]:
        tag = "data-" + entry["to"].split("-")[0]
        assert entry["url"] == f"https://github.com/opencampingdb/data/releases/download/{tag}/{entry['file']}"


def test_a_forged_entry_does_not_survive_later_releases(repo, v1_osm, tmp_path):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    built = chain(repo, tmp_path, 2)
    far = "99991231T235959Z-0000000"
    tamper(built[-1][0], lambda entries: entries + [forged(entries[0], to=far, url="https://example.invalid/x.bin.gz")])
    second = release_folder(repo, tmp_path, 2)[0]
    database.build(second, previous=[built[-1][0]])
    third = release_folder(repo, tmp_path, 3)[0]
    manifest = database.build(third, previous=[second])
    assert all("example.invalid" not in e["url"] and e["to"] != far for e in manifest["changesets"])


def test_previous_base_skips_tags_not_earlier_than_this_release():
    tags = [
        "data-20261031T080000Z",
        "data-20261031T090000Z",  # THIRD's own tag
        "data-99991231T235959Z",  # a tag from the future
        "v1.0",
    ]
    assert database.previous_base(tags, THIRD) == "data-20261031T080000Z"
    assert database.previous_base(tags[1:], THIRD) is None
    assert database.previous_base([], THIRD) is None


DETAIL = "Ring 0400 000 000 for the gate code"


def files_holding(folder, text):
    """The files of a release folder whose bytes, unpacked when gzipped, hold text."""
    found = []
    for path in sorted(folder.iterdir()):
        data = path.read_bytes()
        if path.suffix == ".gz":
            data = gzip.decompress(data)
        if text.encode() in data:
            found.append(path.name)
    return found


@pytest.fixture
def reviewed(repo, v1_osm, tmp_path):
    """A release made on 31 October with one review holding DETAIL, its database built."""
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    add_review(repo, place_ids(repo)[0], "rev_01JBX0000000000000000000AA", text=f"Lovely. {DETAIL}")
    folder = tmp_path / "reviewed"
    build_release(repo, folder, data_version=SECOND, generated="2026-10-31T02:00:00Z")
    database.build(folder)
    assert files_holding(folder, DETAIL)
    return folder


def test_no_release_after_a_removal_holds_the_removed_review(repo, reviewed, tmp_path):
    moderate.remove_review(repo, "rev_01JBX0000000000000000000AA", "personal_details", now="2026-11-01T00:30:00Z")

    # The next release, the first of 1 November: the release before is also
    # the last of 31 October.
    next_one = tmp_path / "next"
    build_release(repo, next_one, data_version="20261101T010000Z-1111111", generated="2026-11-01T01:00:00Z")
    first = database.build(next_one, previous=[reviewed], day=reviewed)
    # A later release the same day: its day changeset would be from the
    # release that still held the review.
    later = tmp_path / "later"
    build_release(repo, later, data_version="20261101T050000Z-2222222", generated="2026-11-01T05:00:00Z")
    second = database.build(later, previous=[next_one], day=reviewed)

    assert files_holding(next_one, DETAIL) == []
    assert files_holding(later, DETAIL) == []
    assert first["changesets"] == []
    assert [(entry["from"], entry["day"]) for entry in second["changesets"]] == [
        ("20261101T010000Z-1111111", False),
    ]


NEXT = "20261101T010000Z-1111111"
REVIEW = "rev_01JBX0000000000000000000AA"


def next_release(repo, tmp_path, reviewed, removed=frozenset()):
    """The next release after reviewed, its database built with a changeset from reviewed when one may be made."""
    folder = tmp_path / "next"
    build_release(repo, folder, data_version=NEXT, generated="2026-11-01T01:00:00Z")
    return folder, database.build(folder, previous=[reviewed], removed=set(removed))


def review_file(repo):
    return next((repo / "reviews").glob("*.ndjson"))


def drop_review_lines(repo):
    path = review_file(repo)
    path.unlink()
    moderate.rerate(repo, {path.stem}, "2026-11-01T00:30:00Z")


def test_a_replacement_by_the_same_contributor_keeps_the_changeset(repo, reviewed, tmp_path):
    path = review_file(repo)
    path.unlink()
    add_review(repo, path.stem, "rev_01JBX0000000000000000000AB", text="Gate is open now.", stars=5,
               created="2026-11-01T00:00:00Z")
    moderate.rerate(repo, {path.stem}, "2026-11-01T00:30:00Z")

    folder, manifest = next_release(repo, tmp_path, reviewed)

    [entry] = manifest["changesets"]
    assert entry["from"] == SECOND
    old = unpack(reviewed, tmp_path, "old.sqlite")
    con = apsw.Connection(str(old))
    apsw.Changeset.apply(gzip.decompress((folder / entry["file"]).read_bytes()), con)
    con.close()
    assert rows(old) == rows(unpack(folder, tmp_path, "new.sqlite"))
    assert [row[0] for row in rows(old)["reviews"]] == ["rev_01JBX0000000000000000000AB"]


def test_an_edit_of_a_review_keeps_the_changeset(repo, reviewed, tmp_path):
    path = review_file(repo)
    path.write_text(path.read_text(encoding="utf-8").replace(DETAIL, "Gate is open"), encoding="utf-8")
    moderate.rerate(repo, {path.stem}, "2026-11-01T00:30:00Z")

    _, manifest = next_release(repo, tmp_path, reviewed)

    assert [entry["from"] for entry in manifest["changesets"]] == [SECOND]


def test_a_hidden_review_drops_the_changeset(repo, reviewed, tmp_path):
    moderate.set_hidden(repo, REVIEW, True, now="2026-11-01T00:30:00Z")

    folder, manifest = next_release(repo, tmp_path, reviewed)

    assert manifest["changesets"] == []
    assert files_holding(folder, DETAIL) == []


def test_an_erased_contributor_drops_the_changeset(repo, reviewed, tmp_path):
    drop_review_lines(repo)

    folder, manifest = next_release(repo, tmp_path, reviewed)

    assert manifest["changesets"] == []
    assert files_holding(folder, DETAIL) == []


def test_a_review_on_the_removed_list_drops_the_changeset_even_when_replaced(repo, reviewed, tmp_path, capsys):
    place = moderate.remove_review(repo, REVIEW, "personal_details", now="2026-11-01T00:30:00Z")
    add_review(repo, place, "rev_01JBX0000000000000000000AB", text="Gate is open now.", created="2026-11-01T00:00:00Z")
    moderate.rerate(repo, {place}, "2026-11-01T00:30:00Z")

    folder, manifest = next_release(repo, tmp_path, reviewed, removed={REVIEW})

    assert manifest["changesets"] == []
    assert files_holding(folder, DETAIL) == []
    assert f"review {REVIEW} of {SECOND} is on the removed list" in capsys.readouterr().out


OLDER = "rev_01JBX0000000000000000000AC"
NEWER = "rev_01JBX0000000000000000000AD"


def two_reviews(repo, v1_osm, tmp_path, holding):
    """A release whose first place has two reviews by one contributor, the one named by holding with DETAIL."""
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    place = place_ids(repo)[0]
    for review_id, created in ((OLDER, "2026-10-01T10:00:00Z"), (NEWER, "2026-10-20T10:00:00Z")):
        text = f"Lovely. {DETAIL}" if review_id == holding else "Quiet spot."
        add_review(repo, place, review_id, text=text, created=created)
    moderate.rerate(repo, {place}, "2026-10-30T00:00:00Z")
    folder = tmp_path / "reviewed"
    build_release(repo, folder, data_version=SECOND, generated="2026-10-31T02:00:00Z")
    database.build(folder)
    assert files_holding(folder, DETAIL)
    return folder


@pytest.mark.parametrize("hidden", [OLDER, NEWER])
def test_hiding_one_of_a_contributors_two_reviews_drops_the_changeset(repo, v1_osm, tmp_path, hidden):
    reviewed = two_reviews(repo, v1_osm, tmp_path, holding=hidden)
    moderate.set_hidden(repo, hidden, True, now="2026-11-01T00:30:00Z")

    folder, manifest = next_release(repo, tmp_path, reviewed)

    assert manifest["changesets"] == []
    assert files_holding(folder, DETAIL) == []


def test_replacing_one_of_a_contributors_two_reviews_keeps_the_changeset(repo, v1_osm, tmp_path):
    reviewed = two_reviews(repo, v1_osm, tmp_path, holding=NEWER)
    path = review_file(repo)
    kept = [line for line in path.read_text(encoding="utf-8").splitlines() if NEWER not in line]
    path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
    add_review(repo, path.stem, "rev_01JBX0000000000000000000AE", text="Gate is open now.", created="2026-11-01T00:00:00Z")
    moderate.rerate(repo, {path.stem}, "2026-11-01T00:30:00Z")

    _, manifest = next_release(repo, tmp_path, reviewed)

    assert [entry["from"] for entry in manifest["changesets"]] == [SECOND]


def test_a_review_that_left_for_an_older_one_drops_the_changeset(repo, v1_osm, tmp_path):
    reviewed = two_reviews(repo, v1_osm, tmp_path, holding=NEWER)
    path = review_file(repo)
    kept = [line for line in path.read_text(encoding="utf-8").splitlines() if NEWER not in line]
    path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
    moderate.rerate(repo, {path.stem}, "2026-11-01T00:30:00Z")

    folder, manifest = next_release(repo, tmp_path, reviewed)

    assert manifest["changesets"] == []
    assert files_holding(folder, DETAIL) == []


def test_the_command_reads_the_removed_list_from_the_root(repo, reviewed, tmp_path):
    place = moderate.remove_review(repo, REVIEW, "personal_details", now="2026-11-01T00:30:00Z")
    add_review(repo, place, "rev_01JBX0000000000000000000AB", text="Gate is open now.")
    moderate.rerate(repo, {place}, "2026-11-01T00:30:00Z")
    folder = tmp_path / "next"
    build_release(repo, folder, data_version=NEXT, generated="2026-11-01T01:00:00Z")

    assert database.main(["--release-dir", str(folder), "--previous", str(reviewed), "--root", str(repo)]) == 0

    assert files_holding(folder, DETAIL) == []
