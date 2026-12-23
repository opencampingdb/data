"""Tests for pipeline.entrances: entrances, the ways in to a place that is an area."""

from pathlib import Path

from pipeline.extract import extract_file

ENTRANCES = Path(__file__).parent / "fixtures" / "entrances.osm"


def by_id(records):
    return {r["osm"]["id"]: r for r in records}


def test_every_driveway_from_a_public_road_is_listed():
    park = by_id(extract_file(ENTRANCES))[1001]
    # Driveways 602 and 603 meet the public road at nodes 210 and 211. The track
    # from the private road and the street inside the park are not joins, and
    # the emergency exit on the north edge is not a way in.
    assert park["facts"]["entrances"] == [
        {"lat": -30.001, "lon": 149.9998, "source": "road_join", "osm_node": 210},
        {"lat": -30.0015, "lon": 149.9998, "source": "road_join", "osm_node": 211},
    ]


def test_an_entrance_node_on_the_outline_is_listed_instead_of_road_joins():
    park = by_id(extract_file(ENTRANCES))[1002]
    # The gate (node 15) is on the outline, and the service gate (node 17) is
    # 4.5 m out, measured east-west. The door of a building inside is not,
    # and the driveway's join with the road is left out once there is a gate.
    assert park["facts"]["entrances"] == [
        {"lat": -30.011, "lon": 150.0, "source": "entrance", "osm_node": 15, "entrance": "main"},
        {"lat": -30.0115, "lon": 150.002047, "source": "entrance", "osm_node": 17, "entrance": "service"},
    ]


def test_a_door_on_the_edge_of_a_hole_is_not_an_entrance():
    park = by_id(extract_file(ENTRANCES))[2001]
    # The door (node 49) is on the building cut out of the park, so the
    # driveway's join with the road is listed instead.
    assert park["facts"]["entrances"] == [
        {"lat": -30.021, "lon": 149.9998, "source": "road_join", "osm_node": 260},
    ]


def test_a_place_that_is_a_point_has_no_entrances():
    camp = by_id(extract_file(ENTRANCES))[31]
    assert "entrances" not in camp["facts"]


def test_entrance_count_is_in_the_stats():
    stats = {}
    extract_file(ENTRANCES, stats)
    assert stats["entrances"] == 3


def test_a_repaired_outline_nested_in_a_collection_keeps_its_edge():
    import shapely

    from pipeline.entrances import Frame

    square = shapely.Polygon([(150.0, -30.0), (150.001, -30.0), (150.001, -30.001), (150.0, -30.001)])
    other = shapely.Polygon([(150.002, -30.0), (150.003, -30.0), (150.003, -30.001), (150.002, -30.001)])
    nested = shapely.GeometryCollection([shapely.MultiPolygon([square, other]), shapely.LineString([(150.0, -30.0), (150.0, -29.999)])])
    frame = Frame(nested)
    assert not frame.edge.is_empty
    assert frame.edge_m(shapely.Point(150.0, -30.0005)) < 1
