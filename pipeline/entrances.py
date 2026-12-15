"""Where a place that is an OSM area is entered from the road.

A place is one point, so an app that opens street-level imagery, or routes
a driver, aims at the point nearest the address rather than the way in.
For every place that is an area (a closed way or a multipolygon), the
extract records the ways in OSM gives:

    entrances  a list of {"lat", "lon", "source", "osm_node"}, and
               "entrance" (the tag's value) for a node source

The source of an entry is one of:

    entrance   a node tagged entrance=* within ENTRANCE_NODE_M of the
               area's outline, such as a gate drawn on the fence line
    road_join  a node where a vehicle way that runs inside the area (an
               access way) meets a public road that does not, within
               JOIN_M of the outline: the end of a driveway

When the outline has entrance nodes, only they are listed: a mapper drew
them on purpose. Otherwise every road join is listed. A place may have
several (a caravan park with two driveways), and the list does not say
which one is the main way in: an app picks, for example the one nearest
the street imagery it finds. Entries are sorted (entrance=main first,
then by node id) and at most MAX_ENTRANCES are kept. Places that are a
single point have no outline, so they get no entrances.

An access way is a highway=service, track, unclassified, residential,
living_street or road way with at least INSIDE_M of its line inside the
outline. A public road is a highway=motorway to tertiary (and their
_link roads), unclassified, residential, living_street or road way whose
access is not private, no, customers, destination or permit, and that is
not an access way of the same place.

The read takes two passes over the file after the places are known: ways
and entrance nodes with locations, then the public roads by node id.
"""

from collections import defaultdict
from pathlib import Path

import osmium
import shapely
from shapely import STRtree

from .common import round_coord

# A gate or entrance node this far from the outline is on its edge. Building
# doors inside the area are tagged entrance=* too, so the margin stays small.
ENTRANCE_NODE_M = 5
# A road join this far from the outline, inside or out, is where the way in starts.
JOIN_M = 30
# An access way runs at least this far inside the outline.
INSIDE_M = 5
MAX_ENTRANCES = 8
METRES_PER_DEGREE = 111_320.0

ACCESS_WAYS = frozenset({"service", "track", "unclassified", "residential", "living_street", "road"})
PUBLIC_ROADS = frozenset({
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
    "unclassified", "residential", "living_street", "road",
})
NOT_PUBLIC = frozenset({"private", "no", "customers", "destination", "permit"})


def find(path: Path, outlines: dict) -> dict:
    """Entrances for each outline: {key: [entry, ...]} for the keys that have any.

    outlines maps any key to a shapely polygon or multipolygon in lon, lat.
    """
    keys = [key for key, outline in outlines.items() if outline is not None and not outline.is_empty]
    if not keys:
        return {}
    polygons = [outlines[key] for key in keys]
    edges = [shapely.boundary(polygon) for polygon in polygons]
    margin = JOIN_M / METRES_PER_DEGREE
    tree = STRtree([shapely.buffer(polygon, margin) for polygon in polygons])

    entrance_nodes: list[tuple[int, str, float, float]] = []
    access: list[tuple[int, int, list[tuple[int, float, float]]]] = []  # way id, outline, nodes
    locations = osmium.index.create_map("flex_mem")
    processor = (
        osmium.FileProcessor(str(path), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations(locations)
        .with_filter(osmium.filter.KeyFilter("highway", "entrance"))
    )
    for obj in processor:
        if obj.is_node():
            value = obj.tags.get("entrance")
            if value and obj.location.valid():
                entrance_nodes.append((obj.id, value, obj.location.lon, obj.location.lat))
            continue
        if obj.tags.get("highway") not in ACCESS_WAYS:
            continue
        try:
            nodes = [(node.ref, node.lon, node.lat) for node in obj.nodes]
        except osmium.InvalidLocationError:
            continue
        if len(nodes) < 2:
            continue
        line = shapely.linestrings([(lon, lat) for _, lon, lat in nodes])
        for o in tree.query(line, predicate="intersects"):
            inside = shapely.intersection(line, polygons[o]).length * METRES_PER_DEGREE
            if inside >= INSIDE_M:
                access.append((obj.id, int(o), nodes))
    del processor, locations

    found: dict[int, list[dict]] = defaultdict(list)
    if entrance_nodes:
        points = shapely.points([(lon, lat) for _, _, lon, lat in entrance_nodes])
        for e, o in zip(*tree.query(points, predicate="intersects")):
            node_id, value, lon, lat = entrance_nodes[e]
            if shapely.distance(edges[o], points[e]) * METRES_PER_DEGREE <= ENTRANCE_NODE_M:
                found[int(o)].append({
                    "lat": round_coord(lat), "lon": round_coord(lon),
                    "source": "entrance", "osm_node": node_id, "entrance": value[:50],
                })

    # Road joins, for the outlines with no entrance node.
    access = [(way_id, o, nodes) for way_id, o, nodes in access if o not in found]
    wanted = {ref for _, _, nodes in access for ref, _, _ in nodes}
    roads_at: dict[int, set[int]] = defaultdict(set)
    processor = osmium.FileProcessor(str(path), osmium.osm.WAY).with_filter(osmium.filter.KeyFilter("highway"))
    for way in processor:
        if way.tags.get("highway") not in PUBLIC_ROADS or way.tags.get("access", "") in NOT_PUBLIC:
            continue
        for node in way.nodes:
            if node.ref in wanted:
                roads_at[node.ref].add(way.id)
    del processor

    access_ids: dict[int, set[int]] = defaultdict(set)
    for way_id, o, _ in access:
        access_ids[o].add(way_id)
    joins: dict[int, dict[int, tuple[float, float]]] = defaultdict(dict)
    for way_id, o, nodes in access:
        for ref, lon, lat in nodes:
            if not roads_at.get(ref, set()) - access_ids[o]:
                continue
            if shapely.distance(edges[o], shapely.Point(lon, lat)) * METRES_PER_DEGREE <= JOIN_M:
                joins[o][ref] = (lon, lat)
    for o, nodes in joins.items():
        for ref, (lon, lat) in nodes.items():
            found[o].append({"lat": round_coord(lat), "lon": round_coord(lon), "source": "road_join", "osm_node": ref})

    return {keys[o]: sorted(entries, key=order)[:MAX_ENTRANCES] for o, entries in found.items()}


def order(entry: dict) -> tuple:
    return (entry.get("entrance") != "main", entry["osm_node"])
