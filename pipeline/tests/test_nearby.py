"""Tests for pipeline.nearby: a pub, fuel, car wash or camp facility inside a place, and the nearest boat ramp."""

from pathlib import Path

import shapely

from pipeline.extract import extract_file
from pipeline.nearby import InsideFeatures

NEARBY = Path(__file__).parent / "fixtures" / "nearby.osm"


def by_osm(records):
    return {(r["osm"]["type"], r["osm"]["id"]): r for r in records}


def test_caravan_park_area_gets_the_pub_fuel_and_car_wash_inside_it():
    park = by_osm(extract_file(NEARBY))[("way", 2001)]
    assert park["facts"]["pub"] is True
    assert park["facts"]["fuel"] is True
    assert park["facts"]["car_wash"] is True


def test_node_only_camp_site_gets_no_pub_fuel_or_car_wash():
    # It lies inside the caravan park beside them, but a node has no area.
    camp = by_osm(extract_file(NEARBY))[("node", 103)]
    assert not {"pub", "fuel", "car_wash"} & set(camp["facts"])


def test_an_object_never_counts_for_itself():
    # The fuel station's own centroid lies inside its own area.
    station = by_osm(extract_file(NEARBY))[("way", 2002)]
    assert "fuel" not in station["facts"]


def test_multipolygon_place_gets_a_car_wash_drawn_as_an_area():
    camp = by_osm(extract_file(NEARBY))[("relation", 4001)]
    assert camp["facts"]["car_wash"] is True
    assert "pub" not in camp["facts"]


def test_pub_outside_the_area_does_not_count():
    # Pub 104 lies 1.1 km north of the caravan park, so only the park has a pub.
    records = extract_file(NEARBY)
    assert [r["osm"]["id"] for r in records if r["facts"].get("pub") is True] == [2001]


def test_a_place_keeps_its_own_pub_fuel_and_car_wash_values():
    # No OSM tag on the place sets these, so the record carries them in from elsewhere.
    inside = InsideFeatures()
    inside.add("pub", -35.0005, 145.0005, ("node", 1))
    inside.add("fuel", -35.0005, 145.0005, ("node", 2))
    inside.add("car_wash", -35.0005, 145.0005, ("node", 3))
    record = {"facts": {"pub": False, "fuel": False, "car_wash": False}}
    inside.set_facts(record, shapely.box(145.0, -35.001, 145.001, -35.0), ("way", 9))
    assert record["facts"] == {"pub": False, "fuel": False, "car_wash": False}


def test_nearest_boat_ramp_within_five_kilometres():
    records = by_osm(extract_file(NEARBY))
    # Ramp 106 is 3,002 m south of the park's centroid. Ramp 2006 is 6 km away.
    assert records[("way", 2001)]["facts"]["nearest_boat_ramp"] == {
        "distance_m": 3000,
        "name": "Fixture Boat Ramp",
    }
    # The node camp is 93 m east of the centroid: 3,004 m, rounded to 3,000.
    assert records[("node", 103)]["facts"]["nearest_boat_ramp"] == {
        "distance_m": 3000,
        "name": "Fixture Boat Ramp",
    }


def test_place_with_no_boat_ramp_within_five_kilometres_has_none():
    camp = by_osm(extract_file(NEARBY))[("way", 2003)]
    assert "nearest_boat_ramp" not in camp["facts"]


def test_a_boat_ramp_does_not_count_for_itself():
    records = by_osm(extract_file(NEARBY))
    ramp, line = records[("node", 106)], records[("way", 2006)]
    assert ramp["kind"] == line["kind"] == "boat_ramp"
    # Each gets the other, 3,002 m away, never itself at 0. The line has no name.
    assert ramp["facts"]["nearest_boat_ramp"] == {"distance_m": 3000}
    assert line["facts"]["nearest_boat_ramp"] == {"distance_m": 3000, "name": "Fixture Boat Ramp"}


def test_counts_of_nearby_features():
    stats = {}
    extract_file(NEARBY, stats)
    # Pubs 101 and 104; fuel station 2002; car washes 102 and 2005.
    assert {fact: stats["inside"][fact] for fact in ("pub", "fuel", "car_wash")} == {"pub": 2, "fuel": 1, "car_wash": 2}
    assert stats["water"]["boat_ramp"] == 2


FACILITIES = Path(__file__).parent / "fixtures" / "facilities.osm"


def test_caravan_park_gets_the_facilities_inside_it():
    park = by_osm(extract_file(FACILITIES))[("way", 5001)]
    for fact in ("toilets", "showers", "hot_water", "drinking_water", "dump_station", "bbq", "laundry",
                 "kitchen", "picnic_tables", "playground", "power", "bins", "cabins"):
        assert park["facts"][fact] is True, fact


def test_a_pool_and_a_bare_fire_pit_set_nothing():
    # Swimming means at or next to the place, and a fire pit does not say fires are allowed.
    park = by_osm(extract_file(FACILITIES))[("way", 5001)]
    assert "swimming" not in park["facts"]
    assert "campfires" not in park["facts"]


def test_own_tags_win_and_private_facilities_do_not_count():
    camp = by_osm(extract_file(FACILITIES))[("way", 5003)]
    assert camp["facts"]["toilets"] is False
    assert "showers" not in camp["facts"]
    # A fire pit with a grate is a barbecue.
    assert camp["facts"]["bbq"] is True


def test_rest_area_takes_facilities_but_not_cabins():
    rest = by_osm(extract_file(FACILITIES))[("way", 5004)]
    assert rest["kind"] == "rest_area"
    assert rest["facts"]["picnic_tables"] is True
    assert "cabins" not in rest["facts"]


def test_other_kinds_take_no_facilities():
    attraction = by_osm(extract_file(FACILITIES))[("way", 5005)]
    assert attraction["kind"] == "attraction"
    assert "toilets" not in attraction["facts"]


def test_a_toilet_block_drawn_as_an_area_counts_for_the_camp_not_for_itself():
    records = by_osm(extract_file(FACILITIES))
    camp, block = records[("way", 5006)], records[("way", 5007)]
    assert camp["facts"]["toilets"] is True
    assert camp["facts"]["showers"] is True
    # A public toilet takes no facility facts, and an object never counts for itself.
    assert block["kind"] == "public_toilet"
    assert "hot_water" not in block["facts"]


def test_a_camp_drawn_as_a_node_takes_no_facilities():
    node = by_osm(extract_file(FACILITIES))[("node", 699)]
    assert not {"toilets", "showers"} & set(node["facts"])


def test_counts_of_facilities():
    stats = {}
    extract_file(FACILITIES, stats)
    assert stats["inside"]["toilets"] == 4  # private toilet 806 is not collected
    assert stats["inside"]["cabins"] == 2
    assert stats["inside"]["pub"] == 0


def test_a_picnic_site_never_counts_for_itself_and_skips_undrinkable_and_private_facilities():
    site = by_osm(extract_file(FACILITIES))[("way", 5010)]
    assert site["kind"] == "picnic_site"
    assert "playground" not in site["facts"]
    assert "drinking_water" not in site["facts"]
    assert "toilets" not in site["facts"]


def test_multipolygon_camp_gets_a_facility_inside_it():
    camp = by_osm(extract_file(FACILITIES))[("relation", 5020)]
    assert camp["facts"]["picnic_tables"] is True


def test_the_record_lists_the_facts_set_from_inside():
    records = by_osm(extract_file(FACILITIES))
    assert sorted(records[("way", 5004)]["inside_facts"]) == ["picnic_tables"]
    # A fact the place's own tags set is not listed.
    assert "toilets" not in records[("way", 5003)]["inside_facts"]
    assert "inside_facts" not in records[("node", 699)]
