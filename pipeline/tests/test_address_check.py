"""Tests for pipeline.gnaf and pipeline.address_check: G-NAF lookups, suburb
corrections and the check of Overture locations against their address."""

import json
import zipfile

import pytest

from pipeline import address_check
from pipeline.address_check import (
    PIN_AGREES_M,
    PIN_CHECKS_FILE,
    check_places,
    corrected_address,
    locality_name,
    pin_check,
    street_point,
)
from pipeline.common import dump_record, place_path
from pipeline.geometry import Geometry
from pipeline.gnaf import Address, lookup, number_key, street_key
from pipeline.overture import import_overture
from pipeline.tests.test_overture_import import G1, LISTS, M, RELEASE, RUN, extract, ov, place, run

ROOT = "G-NAF/G-NAF NOVEMBER 2026/Standard"
LAT, LON = -33.7226, 150.9243
NOW = "2026-12-11T00:00:00Z"


def psv(header, rows):
    return "|".join(header) + "\n" + "".join("|".join(row) + "\n" for row in rows)


def gnaf_zip(path, details, state="NSW"):
    """A G-NAF zip with one street, two localities and the given ADDRESS_DETAIL rows
    (pid, number_first, number_last, flat, lot, locality_pid, postcode, lat, lon, retired)."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{ROOT}/{state}_STREET_LOCALITY_psv.psv", psv(
            ["STREET_LOCALITY_PID", "DATE_RETIRED", "STREET_NAME", "STREET_TYPE_CODE", "STREET_SUFFIX_CODE", "LOCALITY_PID"],
            [["S1", "", "MAJESTIC", "DRIVE", "", "L1"], ["S2", "", "ST KILDA", "ROAD", "N", "L2"], ["S3", "2020-01-01", "OLD", "ROAD", "", "L1"]],
        ))
        z.writestr(f"{ROOT}/{state}_LOCALITY_psv.psv", psv(
            ["LOCALITY_PID", "LOCALITY_NAME"], [["L1", "STANHOPE GARDENS"], ["L2", "MCKINNON"]],
        ))
        z.writestr(f"{ROOT}/{state}_ADDRESS_DETAIL_psv.psv", psv(
            ["ADDRESS_DETAIL_PID", "DATE_RETIRED", "FLAT_NUMBER", "LEVEL_NUMBER", "NUMBER_FIRST", "NUMBER_FIRST_SUFFIX",
             "NUMBER_LAST", "LOT_NUMBER", "LOT_NUMBER_SUFFIX", "STREET_LOCALITY_PID", "LOCALITY_PID", "POSTCODE"],
            [[pid, retired, flat, "", first, "", last, lot, "", street, loc, pc]
             for pid, street, first, last, flat, lot, loc, pc, _, _, retired in details],
        ))
        z.writestr(f"{ROOT}/{state}_ADDRESS_DEFAULT_GEOCODE_psv.psv", psv(
            ["ADDRESS_DETAIL_PID", "LATITUDE", "LONGITUDE", "GEOCODE_TYPE_CODE"],
            [[d[0], str(d[8]), str(d[9]), "PC"] for d in details],
        ))
    return path


def detail(pid, number="30", last="", flat="", lot="", street="S1", locality="L1", postcode="2768", lat=LAT, lon=LON, retired=""):
    return (pid, street, number, last, flat, lot, locality, postcode, lat, lon, retired)


def a(pid="A1", lat=LAT, lon=LON, locality="STANHOPE GARDENS", postcode="2768", unit=False):
    return Address(pid=pid, state="NSW", street="majestic drive", number="30", locality=locality,
                   postcode=postcode, unit=unit, lat=lat, lon=lon, geocode_type="PC")


KEY = ("NSW", "majestic drive", "30")
ADDRESS = {"housenumber": "30", "street": "Majestic Dr", "suburb": "Sydney", "state": "NSW", "postcode": "2768"}


# ------------------------------------------------------------ keys


@pytest.mark.parametrize("given,expected", [
    ("Majestic Dr", "majestic drive"),
    ("MAJESTIC DRIVE", "majestic drive"),
    ("St Kilda Rd N", "st kilda road north"),
    ("ST KILDA ROAD N", "st kilda road north"),
    ("O'Connell St", "oconnell street"),
    ("Esplanade", "esplanade"),
])
def test_street_names_compare_in_one_spelling(given, expected):
    assert street_key(given) == expected


@pytest.mark.parametrize("given,expected", [("30", "30"), ("12A", "12a"), ("Lot 7", "lot 7"), ("22-26", None), ("2/6", None), ("", None)])
def test_house_numbers_compare_as_g_naf_holds_them(given, expected):
    assert number_key(given) == expected


@pytest.mark.parametrize("given,expected", [
    ("STANHOPE GARDENS", "Stanhope Gardens"), ("MCKINNON", "McKinnon"), ("O'CONNOR", "O'Connor"),
    ("BUNDABERG WEST", "Bundaberg West"), ("MOUNT KURING-GAI", "Mount Kuring-gai"), ("VALE OF CLWYDD", "Vale of Clwydd"),
    ("BRIGHTON-LE-SANDS", "Brighton-Le-Sands"), ("DOUGLAS-DALY", "Douglas-Daly"), ("KU-RING-GAI CHASE", "Ku-ring-gai Chase"),
    ("CAMEL'S HUMP", "Camel's Hump"), ("STUN'SAIL BOOM", "Stun'sail Boom"), ("D'AGUILAR", "D'Aguilar"),
    ("MOUNT COOT-THA", "Mount Coot-tha"), ("K'GARI", "K'gari"), ("ERNABELLA (PUKATJA)", "Ernabella (Pukatja)"), ("O.B. FLAT", "O.B. Flat"),
])
def test_g_naf_locality_names_come_out_in_title_case(given, expected):
    assert locality_name(given) == expected


# ------------------------------------------------------------ G-NAF zip


def test_lookup_finds_the_asked_addresses_and_skips_retired_ones(tmp_path):
    path = gnaf_zip(tmp_path / "g.zip", [
        detail("A1"),
        detail("A2", flat="4"),
        detail("A3", number="28", last="32", lat=LAT + 0.001),
        detail("A4", retired="2024-01-01"),
        detail("A5", number="7", lot="7"),
        detail("A6", number="5", street="S2", locality="L2", postcode="3204"),
        detail("A7", street="S3"),
    ])
    found = lookup(path, {KEY, ("NSW", "majestic drive", "lot 7"), ("NSW", "st kilda road north", "5"), ("NSW", "old road", "30")})
    assert [x.pid for x in found[KEY]] == ["A1", "A2", "A3"]
    assert [x.unit for x in found[KEY]] == [False, True, False]
    assert found[KEY][0].locality == "STANHOPE GARDENS" and found[KEY][0].postcode == "2768"
    assert [x.pid for x in found[("NSW", "majestic drive", "lot 7")]] == ["A5"]
    assert found[("NSW", "st kilda road north", "5")][0].locality == "MCKINNON"
    assert ("NSW", "old road", "30") not in found


def test_lookup_skips_a_state_the_zip_does_not_hold(tmp_path):
    path = gnaf_zip(tmp_path / "g.zip", [detail("A1")])
    assert lookup(path, {("VIC", "majestic drive", "30")}) == {}


# ------------------------------------------------------------ the address's point


def test_the_street_address_outranks_its_units():
    point = street_point([a("A1"), a("A2", lat=LAT + 0.0005, unit=True)], "2768")
    assert (point.lat, point.lon, point.locality) == (LAT, LON, "Stanhope Gardens")


def test_a_village_with_only_units_takes_their_mean():
    point = street_point([a("A1", lat=LAT, unit=True), a("A2", lat=LAT + 0.001, unit=True)], None)
    assert point.lat == pytest.approx(LAT + 0.0005)


def test_addresses_spread_wide_are_ambiguous():
    assert street_point([a("A1"), a("A2", lat=LAT + 0.01)], "2768") is None


def test_only_the_addresses_with_the_postcode_count():
    assert street_point([a("A1", postcode="2000")], "2768") is None
    assert street_point([a("A1", postcode="2000"), a("A2", lat=LAT + 0.01)], "2768").lat == LAT + 0.01


def test_two_suburbs_give_a_point_but_no_suburb():
    point = street_point([a("A1"), a("A2", locality="PARKLEA")], "2768")
    assert point is not None and point.locality is None


# ------------------------------------------------------------ suburbs


def test_a_city_named_as_the_suburb_takes_the_g_naf_suburb():
    assert corrected_address(ADDRESS, {KEY: [a()]}) == {**ADDRESS, "suburb": "Stanhope Gardens"}


def test_a_missing_suburb_is_filled():
    address = {k: v for k, v in ADDRESS.items() if k != "suburb"}
    assert corrected_address(address, {KEY: [a()]})["suburb"] == "Stanhope Gardens"


@pytest.mark.parametrize("why,address,found", [
    ("already right, any case", {**ADDRESS, "suburb": "stanhope gardens"}, {KEY: [a()]}),
    ("no postcode", {k: v for k, v in ADDRESS.items() if k != "postcode"}, {KEY: [a()]}),
    ("another postcode", {**ADDRESS, "postcode": "2000"}, {KEY: [a()]}),
    ("not in G-NAF", ADDRESS, {}),
    ("no house number", {k: v for k, v in ADDRESS.items() if k != "housenumber"}, {KEY: [a()]}),
    ("a range", {**ADDRESS, "housenumber": "30-32"}, {KEY: [a()]}),
    ("two suburbs", ADDRESS, {KEY: [a("A1"), a("A2", locality="PARKLEA")]}),
    ("spread wide", ADDRESS, {KEY: [a("A1"), a("A2", lat=LAT + 0.01)]}),
])
def test_a_suburb_is_left_alone_unless_g_naf_is_sure(why, address, found):
    assert corrected_address(address, found) is None


# ------------------------------------------------------------ locations


def overture_place(metres_north=0.0, **changes):
    record = place(name="Parklea Garden Village", metres_north=metres_north, osm=None,
                   facts={"address": dict(ADDRESS)}, sources={"address": "overture", "location": "overture"})
    record["location"] = {"lat": round(LAT + metres_north * M, 6), "lon": LON}
    record.update(changes)
    return record


def test_a_location_from_overture_is_measured_against_its_address():
    check = pin_check(overture_place(metres_north=400), {KEY: [a()]})
    assert check["distance_m"] == 400
    assert check["gnaf"] == {"lat": LAT, "lon": LON}


def test_a_location_from_osm_or_a_person_is_not_checked():
    assert pin_check(overture_place(fact_sources={"address": "overture"}), {KEY: [a()]}) is None
    assert pin_check(overture_place(fact_sources={"address": "overture", "location": "contributed"}), {KEY: [a()]}) is None


def test_only_locations_more_than_150_m_away_are_listed():
    places = {"p1": {**overture_place(metres_north=100), "id": "p1"}, "p2": {**overture_place(metres_north=400), "id": "p2"}}
    assert [c["place"] for c in address_check.pin_checks(places, {KEY: [a()]})] == ["p2"]
    assert PIN_AGREES_M == 150


def test_check_places_corrects_suburbs_and_moves_no_location():
    record = overture_place(metres_north=400)
    changed, suburbs, checks, checked = check_places({record["id"]: record}, lambda keys: {KEY: [a()]} if KEY in keys else {}, NOW)
    new = changed[record["id"]]
    assert new["facts"]["address"]["suburb"] == "Stanhope Gardens"
    assert new["fact_dates"]["address"] == NOW and new["updated"] == NOW
    assert new["location"] == record["location"]
    assert suburbs == [{"place": record["id"], "previous": "Sydney", "suburb": "Stanhope Gardens"}]
    assert checked == 1 and [c["distance_m"] for c in checks] == [400]


def test_check_places_leaves_an_osm_address_alone():
    record = place(facts={"address": dict(ADDRESS)})
    changed, suburbs, _, _ = check_places({record["id"]: record}, lambda keys: {KEY: [a()]}, NOW)
    assert changed == {} and suburbs == []


def test_the_command_writes_the_records_and_the_pin_checks(tmp_path):
    path = gnaf_zip(tmp_path / "g.zip", [detail("A1")])
    root = tmp_path / "repo"
    record = overture_place(metres_north=400)
    target = place_path(root, record["id"])
    target.parent.mkdir(parents=True)
    target.write_text(dump_record(record))
    assert address_check.main(["--gnaf", str(path), "--root", str(root), "--now", NOW, "--report", str(tmp_path / "r.md")]) == 0
    assert json.loads(target.read_text())["facts"]["address"]["suburb"] == "Stanhope Gardens"
    lines = [json.loads(line) for line in (root / PIN_CHECKS_FILE).read_text().splitlines()]
    assert [(c["place"], c["distance_m"]) for c in lines] == [(record["id"], 400)]
    report = (tmp_path / "r.md").read_text()
    assert "Suburbs corrected from G-NAF" in report and "more than 150 m" in report


# ------------------------------------------------------------ in the monthly import


def overture_row(locality="Sydney"):
    return ov(addresses=[{"freeform": "30 Majestic Dr", "locality": locality, "postcode": "2768", "region": "NSW", "country": "AU"}])


def import_with(places, rows, found, links=None):
    return import_overture({p["id"]: p for p in places}, extract(*rows), links or {}, LISTS, now=RUN, geometry=Geometry(),
                           gnaf=lambda keys: {k: v for k, v in found.items() if k in keys})


def test_the_import_takes_the_g_naf_suburb_for_an_overture_address():
    result = import_with([place()], [overture_row()], {KEY: [a(lat=-35.0, lon=145.0)]})
    record = result.records[place()["id"]]
    assert record["facts"]["address"]["suburb"] == "Stanhope Gardens"
    assert record["fact_sources"]["address"] == "overture"
    assert result.suburbs == [{"place": place()["id"], "previous": "Sydney", "suburb": "Stanhope Gardens"}]


def test_a_corrected_suburb_is_no_change_the_next_month():
    first = import_with([place()], [overture_row()], {KEY: [a(lat=-35.0, lon=145.0)]}).records[place()["id"]]
    second = import_with([first], [overture_row()], {KEY: [a(lat=-35.0, lon=145.0)]})
    assert second.records == {} and second.fills == [] and second.suburbs == []


def test_without_g_naf_the_import_keeps_overtures_suburb_and_checks_nothing():
    result = run([place()], [overture_row()])
    assert result.records[place()["id"]]["facts"]["address"]["suburb"] == "Sydney"
    assert result.suburbs == [] and result.pin_checks is None


def test_the_import_lists_a_published_candidate_away_from_its_address():
    candidate = overture_place(metres_north=2000, id="ocdb_01M66CKP2X55A8CVGR95ZFJ1C0")
    links = {candidate["id"]: {"gers": G1, "release": RELEASE}}
    result = import_with([candidate], [overture_row()], {KEY: [a()]}, links)
    assert [(c["place"], c["distance_m"]) for c in result.pin_checks] == [(candidate["id"], 2000)]
    assert result.pin_checked == 1
    assert result.records[candidate["id"]]["location"] == candidate["location"]


def test_the_newest_gda2020_zip_is_downloaded():
    from pipeline.gnaf import zip_url

    package = {"result": {"resources": [
        {"name": "AUG 2026 - Geoscape G-NAF - GDA2020", "format": "ZIP", "created": "2026-09-01T00:00:00", "url": "https://x/aug.zip"},
        {"name": "NOV 2026 - Geoscape G-NAF - GDA94", "format": "ZIP", "created": "2026-12-01T00:52:19", "url": "https://x/nov94.zip"},
        {"name": "NOV 2026 - Geoscape G-NAF - GDA2020", "format": "ZIP", "created": "2026-12-01T00:47:12", "url": "https://x/nov.zip"},
        {"name": "G-NAF Release Report", "format": "PDF", "created": "2026-12-02T00:00:00", "url": "https://x/r.pdf"},
    ]}}
    assert zip_url(package) == "https://x/nov.zip"
    with pytest.raises(ValueError):
        zip_url({"result": {"resources": []}})
