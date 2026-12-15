"""Where a place that is an OSM area is entered from the road.

A place is one point, so an app that opens street-level imagery, or routes
a driver, aims at the point nearest the address rather than the way in.
For every place that is an area (a closed way or a multipolygon), the
extract records the ways in OSM gives:

    entrances  a list of {"lat", "lon", "source", "osm_node"}, and
               "entrance" (the tag's value) for a node source

The source of an entry is one of:

    entrance   a node tagged entrance=* (other than emergency, exit or no)
               within ENTRANCE_NODE_M of the
               area's outer edge, such as a gate drawn on the fence line
               (the edge of a hole, such as a building, does not count)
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

Distances are in metres on the flat projection pipeline.water uses,
around each outline's centre.

The read takes two passes over the file after the places are known: ways
and entrance nodes with locations, then the public roads by node id.
"""

import math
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
# Distances are on the flat projection pipeline.water uses: degrees of
# latitude in metres, longitude scaled by the cosine of the latitude.
METRES_PER_DEGREE = 111_195.0

ACCESS_WAYS = frozenset({"service", "track", "unclassified", "residential", "living_street", "road"})
PUBLIC_ROADS = frozenset({
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
    "unclassified", "residential", "living_street", "road",
})
NOT_PUBLIC = frozenset({"private", "no", "customers", "destination", "permit"})
# entrance=* values that are not a way in.
NOT_A_WAY_IN = frozenset({"emergency", "exit", "no"})


def find(path: Path, outlines: dict) -> dict:
    """Entrances for each outline: {key: [entry, ...]} for the keys that have any.

    outlines maps any key to a shapely polygon or multipolygon in lon, lat.
    """
    keys = [key for key, outline in outlines.items() if outline is not None and not outline.is_empty]
    if not keys:
        return {}
    frames = [Frame(outlines[key]) for key in keys]
    # The search box is wide enough in longitude too, where a degree is shorter.
    tree = STRtree([shapely.buffer(outlines[key], frame.margin_deg) for key, frame in zip(keys, frames)])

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
            if value and value not in NOT_A_WAY_IN and obj.location.valid():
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
            if frames[o].inside_m(line) >= INSIDE_M:
                access.append((obj.id, int(o), nodes))
    del processor, locations

    found: dict[int, list[dict]] = defaultdict(list)
    if entrance_nodes:
        points = shapely.points([(lon, lat) for _, _, lon, lat in entrance_nodes])
        for e, o in zip(*tree.query(points, predicate="intersects")):
            node_id, value, lon, lat = entrance_nodes[e]
            if frames[o].edge_m(points[e]) <= ENTRANCE_NODE_M:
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
            if frames[o].edge_m(shapely.Point(lon, lat)) <= JOIN_M:
                joins[o][ref] = (lon, lat)
    for o, nodes in joins.items():
        for ref, (lon, lat) in nodes.items():
            found[o].append({"lat": round_coord(lat), "lon": round_coord(lon), "source": "road_join", "osm_node": ref})

    return {keys[o]: sorted(entries, key=order)[:MAX_ENTRANCES] for o, entries in found.items()}


class Frame:
    """One outline on a flat projection in metres around its centre.

    Its edge is the outer rings only: the edge of a hole is inside the place,
    such as a building, and a door there is not a way in.
    """

    def __init__(self, outline) -> None:
        centre = outline.centroid
        self.lon, self.lat = centre.x, centre.y
        self.scale = max(math.cos(math.radians(self.lat)), 0.01)
        self.margin_deg = JOIN_M / (METRES_PER_DEGREE * self.scale)
        self.polygon = self.project(outline)
        self.edge = shapely.MultiLineString([g.exterior for g in polygons_in(self.polygon)])

    def project(self, geometry):
        def to_metres(coords):
            out = coords.copy()
            out[:, 0] = (coords[:, 0] - self.lon) * self.scale * METRES_PER_DEGREE
            out[:, 1] = (coords[:, 1] - self.lat) * METRES_PER_DEGREE
            return out
        return shapely.transform(geometry, to_metres)

    def edge_m(self, geometry) -> float:
        """Metres from a geometry in lon, lat to the outline's outer edge."""
        return shapely.distance(self.edge, self.project(geometry))

    def inside_m(self, line) -> float:
        """Metres of a line in lon, lat that lie inside the outline."""
        return shapely.intersection(self.project(line), self.polygon).length


def polygons_in(geometry) -> list:
    """Every polygon in a geometry, at any depth: make_valid can nest a
    multipolygon inside a geometry collection."""
    if geometry.geom_type == "Polygon":
        return [geometry]
    if geometry.geom_type in ("MultiPolygon", "GeometryCollection"):
        return [p for part in shapely.get_parts(geometry) for p in polygons_in(part)]
    return []


def order(entry: dict) -> tuple:
    return (entry.get("entrance") != "main", entry["osm_node"])
