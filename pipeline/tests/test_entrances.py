"""Tests for pipeline.entrances: entrances, the ways in to a place that is an area."""

from pathlib import Path

from pipeline.extract import extract_file

ENTRANCES = Path(__file__).parent / "fixtures" / "entrances.osm"


def by_id(records):
    return {r["osm"]["id"]: r for r in records}


def test_every_driveway_from_a_public_road_is_listed():
    park = by_id(extract_file(ENTRANCES))[1001]
    # Driveways 602 and 603 meet the public road at nodes 210 and 211. The track
    # from the private road and the street inside the park are not joins.
    assert park["facts"]["entrances"] == [
        {"lat": -30.001, "lon": 149.9998, "source": "road_join", "osm_node": 210},
        {"lat": -30.0015, "lon": 149.9998, "source": "road_join", "osm_node": 211},
    ]


def test_an_entrance_node_on_the_outline_is_listed_instead_of_road_joins():
    park = by_id(extract_file(ENTRANCES))[1002]
    # The gate (node 15) is on the outline. The door of a building inside is not,
    # and the driveway's join with the road is left out once there is a gate.
    assert park["facts"]["entrances"] == [
        {"lat": -30.011, "lon": 150.0, "source": "entrance", "osm_node": 15, "entrance": "main"},
    ]


def test_a_place_that_is_a_point_has_no_entrances():
    camp = by_id(extract_file(ENTRANCES))[31]
    assert "entrances" not in camp["facts"]


def test_entrance_count_is_in_the_stats():
    stats = {}
    extract_file(ENTRANCES, stats)
    assert stats["entrances"] == 2
