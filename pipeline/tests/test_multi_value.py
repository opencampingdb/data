"""Tests for multi-value tags in pipeline.extract (amenity=fuel;cafe and the like)."""

from pathlib import Path

from pipeline.extract import extract_file, wanted_value

MULTI = Path(__file__).parent / "fixtures" / "multi_value.osm"


def by_osm(records):
    return {(r["osm"]["type"], r["osm"]["id"]): r for r in records}


def test_wanted_value_takes_the_first_value_the_extract_wants():
    assert wanted_value("amenity", "fuel;cafe;fast_food") == "fuel"
    assert wanted_value("amenity", "restaurant; pub") == "pub"
    assert wanted_value("shop", "convenience;gas") == "gas"
    assert wanted_value("amenity", "restaurant;cafe") is None
    assert wanted_value("amenity", "fuel") is None  # a single value needs nothing
    assert wanted_value("name", "a;fuel") is None


def test_places_with_multi_value_tags_are_kept():
    records = by_osm(extract_file(MULTI))
    assert records[("node", 901)]["kind"] == "fuel"
    assert records[("node", 902)]["kind"] == "roofed_accommodation"
    assert records[("way", 9001)]["kind"] == "free_camp"
    assert ("node", 903) not in records


def test_a_single_wanted_value_wins_over_a_multi_value_tag():
    pub = by_osm(extract_file(MULTI))[("node", 904)]
    assert pub["kind"] == "food_and_drink"


def test_a_value_that_is_not_a_place_does_not_block_a_multi_value_tag():
    lodge = by_osm(extract_file(MULTI))[("node", 905)]
    assert lodge["kind"] == "backpacker_hostel"


def test_a_multi_value_facility_counts_inside_a_camp_site():
    camp = by_osm(extract_file(MULTI))[("way", 9001)]
    assert camp["facts"]["toilets"] is True


def test_the_count_of_multi_value_tags_is_logged():
    stats = {}
    extract_file(MULTI, stats)
    assert stats["multi_value_tags"] == 6
