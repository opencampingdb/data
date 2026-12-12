"""Tests for pipeline.addresses: the address file built from G-NAF and the
suburb boundaries, and how the release completes each record's address."""

import io
import json
import zipfile

import pytest
import shapefile
from shapely.geometry import Polygon

from pipeline import addresses
from pipeline.addresses import (
    ADDRESS_FILE,
    Addresses,
    Localities,
    address_entry,
    build,
    house_number,
    load_address_file,
    locality_zip_urls,
    read_addresses,
    read_localities,
    street_name,
    with_address,
)
from pipeline.common import GNAF, OVERTURE, dump_line
from pipeline.geometry import Geometry
from pipeline.tests.test_address_check import ROOT, psv

# Two suburbs side by side: Octoville west of 150.0, Exampleton east of it.
OCTO = Polygon([(149.9, -34.1), (150.0, -34.1), (150.0, -33.9), (149.9, -33.9)])
EXAMPLE = Polygon([(150.0, -34.1), (150.1, -34.1), (150.1, -33.9), (150.0, -33.9)])
LAT, LON = -34.0, 150.05  # in Exampleton


def localities():
    return Localities([OCTO, EXAMPLE], [("L1", "Octoville", "NSW"), ("L2", "Exampleton", "NSW")])


def found(*points):
    """Addresses from (lat, lon, number, street, locality, postcode) tuples, every one counted for its locality's postcodes."""
    result = Addresses()
    for lat, lon, number, street, locality, postcode in points:
        result.add(lat, lon, number, street, locality, postcode)
        result.postcodes[locality][postcode] += 1
    return result


def place(group="overnight", lat=LAT, lon=LON, address=None, source=None, osm=None, place_id="ocdb_1"):
    record = {"id": place_id, "group": group, "location": {"lat": lat, "lon": lon}, "facts": {}, "fact_sources": {}, "osm": osm}
    if address is not None:
        record["facts"]["address"] = address
        record["fact_sources"]["address"] = source
    return record


M = 1 / 111_320  # about a metre of latitude, in degrees


# ------------------------------------------------------------ names and numbers


@pytest.mark.parametrize("name,kind,suffix,expected", [
    ("CHARLOTTE", "STREET", "", "Charlotte Street"),
    ("ST KILDA", "ROAD", "N", "St Kilda Road North"),
    ("THE ESPLANADE", "", "", "The Esplanade"),
    ("O'CONNELL", "STREET", "", "O'Connell Street"),
])
def test_street_names_are_written_out(name, kind, suffix, expected):
    assert street_name(name, kind, suffix) == expected


@pytest.mark.parametrize("row,expected", [
    ({"NUMBER_FIRST": "12"}, "12"),
    ({"NUMBER_FIRST": "12", "NUMBER_FIRST_SUFFIX": "A"}, "12A"),
    ({"NUMBER_FIRST": "12", "NUMBER_LAST": "14"}, "12-14"),
    ({"LOT_NUMBER": "7"}, "Lot 7"),
    ({}, None),
])
def test_house_numbers(row, expected):
    assert house_number(row) == expected


# ------------------------------------------------------------ one place


def test_suburb_state_and_postcode_come_from_the_boundary_and_g_naf():
    entry = address_entry(place(group="attraction"), localities(), found((LAT, LON + 0.01, "9", "Example Road", "L2", "2999")), Geometry())
    assert entry == {"place": "ocdb_1", "lat": LAT, "lon": LON, "suburb": "Exampleton", "state": "NSW", "postcode": "2999"}


def test_a_place_outside_every_suburb_gets_no_entry():
    assert address_entry(place(lat=-30.0, lon=140.0), localities(), found(), Geometry()) is None


def test_a_suburb_with_two_postcodes_takes_the_nearest():
    near = (LAT + 50 * M, LON, "1", "Near Street", "L2", "2998")
    far = (LAT + 800 * M, LON, "2", "Far Street", "L2", "2999")
    more_far = (LAT + 900 * M, LON, "3", "Far Street", "L2", "2999")
    entry = address_entry(place(group="attraction"), localities(), found(near, far, more_far), Geometry())
    assert entry["postcode"] == "2998"


def test_a_point_place_on_one_address_gets_its_number_and_street():
    entry = address_entry(place(), localities(), found((LAT + 10 * M, LON, "10", "Charlotte Street", "L2", "4225")), Geometry())
    assert (entry["housenumber"], entry["street"], entry["matched"]) == ("10", "Charlotte Street", "point")


def test_a_matched_address_brings_its_own_suburb_and_postcode():
    entry = address_entry(place(), localities(), found(
        (LAT + 10 * M, LON, "327", "Eastern Valley Way", "L1", "2068"),
        (LAT + 900 * M, LON, "1", "Other Street", "L2", "2069"),
    ), Geometry())
    assert (entry["suburb"], entry["postcode"], entry["housenumber"]) == ("Octoville", "2068", "327")


def test_a_point_place_more_than_25_m_from_an_address_gets_no_number():
    entry = address_entry(place(), localities(), found((LAT + 40 * M, LON, "10", "Charlotte Street", "L2", "4225")), Geometry())
    assert "housenumber" not in entry and entry["postcode"] == "4225"


def test_two_addresses_equally_close_give_no_number():
    entry = address_entry(place(), localities(), found(
        (LAT + 10 * M, LON, "10", "Charlotte Street", "L2", "4225"),
        (LAT - 12 * M, LON, "12", "Charlotte Street", "L2", "4225"),
    ), Geometry())
    assert "housenumber" not in entry


def test_the_same_address_twice_still_matches():
    entry = address_entry(place(), localities(), found(
        (LAT + 10 * M, LON, "10", "Charlotte Street", "L2", "4225"),
        (LAT + 11 * M, LON, "10", "Charlotte Street", "L2", "4225"),
    ), Geometry())
    assert entry["housenumber"] == "10"


def test_a_lookout_never_takes_a_nearby_number():
    entry = address_entry(place(group="attraction"), localities(), found((LAT + 5 * M, LON, "10", "Charlotte Street", "L2", "4225")), Geometry())
    assert "housenumber" not in entry


def test_an_area_takes_the_one_address_inside_its_outline():
    outline = Polygon([(LON - 0.001, LAT - 0.001), (LON + 0.001, LAT - 0.001), (LON + 0.001, LAT + 0.001), (LON - 0.001, LAT + 0.001)])
    geometry = Geometry(areas={"way/5": outline})
    record = place(group="attraction", osm={"type": "way", "id": 5})
    entry = address_entry(record, localities(), found(
        (LAT + 0.0005, LON, "100", "Park Road", "L2", "4225"),
        (LAT + 0.005, LON, "200", "Park Road", "L2", "4225"),
    ), geometry)
    assert (entry["housenumber"], entry["street"], entry["matched"]) == ("100", "Park Road", "outline")


def test_an_area_with_two_addresses_inside_gets_no_number():
    outline = Polygon([(LON - 0.001, LAT - 0.001), (LON + 0.001, LAT - 0.001), (LON + 0.001, LAT + 0.001), (LON - 0.001, LAT + 0.001)])
    geometry = Geometry(areas={"way/5": outline})
    entry = address_entry(place(osm={"type": "way", "id": 5}), localities(), found(
        (LAT + 0.0005, LON, "100", "Park Road", "L2", "4225"),
        (LAT - 0.0005, LON, "102", "Park Road", "L2", "4225"),
    ), geometry)
    assert "housenumber" not in entry


def test_build_skips_merged_places_and_sorts_by_id():
    places = {"ocdb_2": place(place_id="ocdb_2"), "ocdb_1": place(place_id="ocdb_1"), "ocdb_3": {**place(place_id="ocdb_3"), "status": "merged"}}
    lines = build(places, localities(), found(), Geometry())
    assert [line["place"] for line in lines] == ["ocdb_1", "ocdb_2"]


# ------------------------------------------------------------ the release


ENTRY = {"place": "ocdb_1", "lat": LAT, "lon": LON, "suburb": "Kirra", "state": "QLD", "postcode": "4225", "housenumber": "10", "street": "Charlotte Street", "matched": "point"}


def test_a_place_without_an_address_takes_the_whole_g_naf_one():
    released = with_address(place(), ENTRY)
    assert released["facts"]["address"] == {"housenumber": "10", "street": "Charlotte Street", "suburb": "Kirra", "state": "QLD", "postcode": "4225"}
    assert released["fact_sources"]["address"] == GNAF
    assert "fact_dates" not in released


def test_a_suburb_only_entry_gives_a_suburb_only_address():
    entry = {"place": "ocdb_1", "lat": LAT, "lon": LON, "suburb": "Exampleton", "state": "NSW", "postcode": "2999"}
    assert with_address(place(), entry)["facts"]["address"] == {"suburb": "Exampleton", "state": "NSW", "postcode": "2999"}


def test_an_overture_address_takes_the_official_suburb_state_and_postcode():
    record = place(address={"housenumber": "10", "street": "Charlotte St", "suburb": "Gold Coast", "state": "QLD", "postcode": "4225"}, source=OVERTURE)
    record["fact_dates"] = {"address": "2026-12-01T00:00:00Z"}
    released = with_address(record, ENTRY)
    assert released["facts"]["address"] == {"housenumber": "10", "street": "Charlotte St", "suburb": "Kirra", "state": "QLD", "postcode": "4225"}
    assert released["fact_sources"]["address"] == OVERTURE
    assert released["fact_dates"] == {"address": "2026-12-01T00:00:00Z"}


def test_an_overture_address_on_another_street_keeps_its_suburb():
    address = {"housenumber": "443", "street": "Long Gully Road", "suburb": "Pomonal", "state": "VIC", "postcode": "3381"}
    record = place(address=address, source=OVERTURE)
    assert with_address(record, ENTRY) is record


def test_an_overture_suburb_is_replaced_whole_even_without_a_postcode():
    record = place(address={"street": "Charlotte St", "suburb": "Gold Coast", "state": "QLD", "postcode": "4217"}, source=OVERTURE)
    entry = {k: v for k, v in ENTRY.items() if k != "postcode"}
    assert with_address(record, entry)["facts"]["address"] == {"street": "Charlotte St", "suburb": "Kirra", "state": "QLD"}


def test_a_place_that_moved_since_the_file_was_built_is_left_alone():
    record = place(lat=LAT + 100 * M)
    assert with_address(record, ENTRY) is record


def test_an_osm_address_keeps_its_values_and_gains_the_missing_ones():
    record = place(address={"housenumber": "5", "street": "Beach Road"}, source="osm")
    released = with_address(record, ENTRY)
    assert released["facts"]["address"] == {"housenumber": "5", "street": "Beach Road", "suburb": "Kirra", "state": "QLD", "postcode": "4225"}
    assert released["fact_sources"]["address"] == "osm"


def test_an_osm_street_without_a_number_takes_the_number_on_the_same_street():
    record = place(address={"street": "Charlotte St", "suburb": "Kirra"}, source="osm")
    assert with_address(record, ENTRY)["facts"]["address"]["housenumber"] == "10"


def test_a_number_on_another_street_is_never_taken():
    record = place(address={"street": "Beach Road"}, source="osm")
    assert "housenumber" not in with_address(record, ENTRY)["facts"]["address"]


def test_an_owner_suburb_that_differs_keeps_its_own_postcode_gap():
    record = place(address={"street": "Beach Road", "suburb": "Coolangatta"}, source="owner")
    released = with_address(record, ENTRY)
    assert released["facts"]["address"] == {"street": "Beach Road", "suburb": "Coolangatta"}
    assert released is record


def test_a_complete_address_is_left_as_it_is():
    record = place(address={"housenumber": "5", "street": "Beach Road", "suburb": "Kirra", "state": "QLD", "postcode": "4225"}, source="feedback")
    assert with_address(record, ENTRY) is record


def test_the_record_passed_in_is_not_changed():
    record = place(address={"street": "Beach Road"}, source="osm")
    before = json.loads(json.dumps(record))
    with_address(record, ENTRY)
    assert record == before


def test_no_entry_leaves_the_record():
    record = place()
    assert with_address(record, None) is record


# ------------------------------------------------------------ files


def shapefile_zip(path, state, rows):
    """A locality zip like Geoscape's: rows of (LOC_PID, LOC_NAME, polygon)."""
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    with shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON) as w:
        w.field("LOC_PID", "C")
        w.field("LOC_NAME", "C")
        w.field("STATE", "C")
        for pid, name, polygon in rows:
            w.poly([list(polygon.exterior.coords)[::-1]])
            w.record(pid, name, state)
    base = f"{state}_LOC_GDA2020/{state.lower()}_localities"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(base + ".shp", shp.getvalue())
        z.writestr(base + ".shx", shx.getvalue())
        z.writestr(base + ".dbf", dbf.getvalue())
    return path


def test_a_suburb_wins_over_an_act_district(tmp_path):
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    with shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON) as w:
        for name in ("LOC_PID", "LOC_NAME", "LOC_CLASS", "STATE"):
            w.field(name, "C")
        w.poly([list(EXAMPLE.exterior.coords)[::-1]])
        w.record("A0", "Example District", "District", "ACT")
        w.poly([list(EXAMPLE.exterior.coords)[::-1]])
        w.record("A9", "Exampleton", "Gazetted Locality", "ACT")
    with zipfile.ZipFile(tmp_path / "act_loc_gda2020.zip", "w") as z:
        for ext, data in ((".shp", shp), (".shx", shx), (".dbf", dbf)):
            z.writestr("ACT_LOC_GDA2020/act_localities" + ext, data.getvalue())
    assert read_localities(tmp_path).at(LAT, LON) == ("A9", "Exampleton", "ACT")


def test_an_act_district_is_the_suburb_of_rural_land():
    found_localities = Localities([EXAMPLE], [("A0", "Paddys River", "ACT")], [True])
    assert found_localities.at(LAT, LON) == ("A0", "Paddys River", "ACT")


def test_read_localities_finds_the_suburb_of_a_point(tmp_path):
    shapefile_zip(tmp_path / "nsw_loc_gda2020.zip", "NSW", [("L1", "Octoville", OCTO), ("L2", "Exampleton", EXAMPLE)])
    found_localities = read_localities(tmp_path)
    assert found_localities.at(LAT, LON) == ("L2", "Exampleton", "NSW")
    assert found_localities.at(LAT, 149.95) == ("L1", "Octoville", "NSW")
    assert found_localities.at(-20.0, 130.0) is None


def g_naf_zip(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{ROOT}/NSW_STREET_LOCALITY_psv.psv", psv(
            ["STREET_LOCALITY_PID", "DATE_RETIRED", "STREET_NAME", "STREET_TYPE_CODE", "STREET_SUFFIX_CODE", "LOCALITY_PID"],
            [["S1", "", "EXAMPLE", "ROAD", "", "L2"]],
        ))
        z.writestr(f"{ROOT}/NSW_ADDRESS_DETAIL_psv.psv", psv(
            ["ADDRESS_DETAIL_PID", "DATE_RETIRED", "FLAT_NUMBER", "LEVEL_NUMBER", "NUMBER_FIRST", "NUMBER_FIRST_SUFFIX",
             "NUMBER_LAST", "NUMBER_LAST_SUFFIX", "LOT_NUMBER", "LOT_NUMBER_SUFFIX", "STREET_LOCALITY_PID", "LOCALITY_PID", "POSTCODE"],
            [
                ["A1", "", "", "", "9", "", "", "", "", "", "S1", "L2", "2999"],
                ["A2", "", "3", "", "9", "", "", "", "", "", "S1", "L2", "2999"],  # a unit: left out of the grid
                ["A3", "2020-01-01", "", "", "11", "", "", "", "", "", "S1", "L2", "2999"],  # retired
                ["A4", "", "", "", "1", "", "", "", "", "", "S1", "L1", "2888"],  # far away, counted for its postcode only
            ],
        ))
        z.writestr(f"{ROOT}/NSW_ADDRESS_DEFAULT_GEOCODE_psv.psv", psv(
            ["ADDRESS_DETAIL_PID", "LATITUDE", "LONGITUDE"],
            [["A1", str(LAT), str(LON)], ["A2", str(LAT), str(LON)], ["A3", str(LAT), str(LON)], ["A4", "-30.0", "140.0"]],
        ))
    return path


def test_read_addresses_keeps_current_street_addresses_near_the_places(tmp_path):
    result = read_addresses(g_naf_zip(tmp_path / "g.zip"), set(addresses.cells_near(LAT, LON)))
    assert list(zip(result.number, result.street, result.postcode)) == [("9", "Example Road", "2999")]
    assert result.postcodes["L2"] == {"2999": 2}
    assert result.postcodes["L1"] == {"2888": 1}


def test_the_command_writes_the_address_file(tmp_path):
    root = tmp_path / "repo"
    from pipeline.common import dump_record, place_path
    record = {"id": "ocdb_01AAAAAAAAAAAAAAAAAAAAAAAA", "group": "overnight", "location": {"lat": LAT, "lon": LON}, "facts": {}, "fact_sources": {}, "osm": None}
    path = place_path(root, record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_record(record), encoding="utf-8")
    loc = tmp_path / "loc"
    loc.mkdir()
    shapefile_zip(loc / "nsw_loc_gda2020.zip", "NSW", [("L1", "Octoville", OCTO), ("L2", "Exampleton", EXAMPLE)])
    assert addresses.main(["--gnaf", str(g_naf_zip(tmp_path / "g.zip")), "--localities", str(loc), "--root", str(root)]) == 0
    assert load_address_file(root) == {record["id"]: {
        "place": record["id"], "lat": LAT, "lon": LON, "suburb": "Exampleton", "state": "NSW", "postcode": "2999",
        "housenumber": "9", "street": "Example Road", "matched": "point",
    }}
    assert (root / ADDRESS_FILE).read_text().endswith("\n")


def test_locality_zip_urls_take_the_gda2020_shapefile_of_each_state():
    answer = {"result": {"results": [
        {"title": "NSW Suburb/Locality Boundaries - Geoscape Administrative Boundaries", "resources": [
            {"format": "ZIP", "name": "Nov 2026 NSW Suburb Locality Boundaries GDA2020", "url": "https://example.org/nsw-new.zip", "created": "2026-11-10"},
            {"format": "ZIP", "name": "Aug 2026 NSW Suburb Locality Boundaries GDA2020", "url": "https://example.org/nsw-old.zip", "created": "2026-08-10"},
            {"format": "ZIP", "name": "Nov 2026 NSW Suburb Locality Boundaries GDA94", "url": "https://example.org/nsw-94.zip", "created": "2026-11-10"},
        ]},
        {"title": "Something else", "resources": [{"format": "ZIP", "name": "GDA2020", "url": "https://example.org/x.zip"}]},
    ]}}
    assert locality_zip_urls(answer) == ["https://example.org/nsw-new.zip"]


# ------------------------------------------------------------ a whole release


def test_a_release_completes_addresses_and_passes_validation(repo, tmp_path):
    from pipeline.tests.test_osm_fact_dates import PLACE_ID, place as release_place, released, write
    from pipeline.validate import validate_release, validate_repo

    record = release_place()
    write(repo, record)
    (repo / ADDRESS_FILE).parent.mkdir(parents=True, exist_ok=True)
    line = {**ENTRY, "place": PLACE_ID, **record["location"]}
    (repo / ADDRESS_FILE).write_text(dump_line(line) + "\n", encoding="utf-8")
    record = next(r for r in released(repo, tmp_path) if r["id"] == PLACE_ID)
    assert record["facts"]["address"]["suburb"] == "Kirra"
    assert record["fact_sources"]["address"] == GNAF
    assert "address" not in record["fact_dates"]
    assert validate_release(tmp_path / "dist") == []
    assert validate_repo(repo) == []


def test_places_files_never_hold_a_suburb_only_address(repo):
    from pipeline.tests.test_osm_fact_dates import place as release_place, write
    from pipeline.validate import validate_repo

    write(repo, release_place(facts={"address": {"suburb": "Kirra"}}, sources={"address": "osm"}))
    assert any("only a released address may hold a suburb alone" in error for error in validate_repo(repo))


def test_places_files_never_hold_a_gnaf_address(repo):
    from pipeline.tests.test_osm_fact_dates import place as release_place, write
    from pipeline.validate import validate_repo

    write(repo, release_place(facts={"address": {"suburb": "Kirra"}}, sources={"address": GNAF}))
    assert any("gnaf addresses are completed by the release" in error for error in validate_repo(repo))
