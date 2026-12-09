"""Facilities and businesses inside a place drawn as an area.

The extract collects these OSM objects in the same read as the places, each
as one point: a node at its position, a closed way or a multipolygon at the
centroid of its area.

On any place:

    amenity=pub       sets pub
    amenity=fuel      sets fuel
    amenity=car_wash  sets car_wash

On a place to stay (the overnight group), a rest area or a picnic site:

    amenity=toilets                                  sets toilets
    amenity=toilets with shower=yes, hot or cold     also sets showers
    amenity=toilets with shower=hot                  also sets hot_water
    amenity=shower                                   sets showers
    amenity=shower with hot_water=yes                also sets hot_water
    amenity=drinking_water or water_point            sets drinking_water
    man_made=water_tap with drinking_water=yes       sets drinking_water
    amenity=sanitary_dump_station                    sets dump_station
    amenity=bbq                                      sets bbq
    leisure=firepit with grate=yes                   sets bbq
    amenity=washing_machine or shop=laundry          sets laundry
    amenity=kitchen                                  sets kitchen
    leisure=picnic_table                             sets picnic_tables
    amenity=shelter with shelter_type=picnic_shelter sets picnic_tables
    leisure=playground                               sets playground
    amenity=power_supply                             sets power
    amenity=waste_basket                             sets bins

and on a place to stay only, building=cabin sets cabins.

The tag list follows osmpoidb's "POI in POI" camp site SQL
(https://github.com/giggls/osmpoidb, Apache-2.0), which Open Camping Map uses.
A facility tagged access=private or access=no (alone or in a ; list) does
not count, nor a water point or fountain tagged drinking_water=no. A swimming
pool does not set swimming, which means swimming at or next to the place,
and a fire pit does not set campfires, since a fire pit does not say fires
are allowed.

set_facts sets each fact to true on a place that is an area (a closed way or
a multipolygon) with such a point inside it or on its edge. An object never
counts for itself, so a fuel station drawn as an area does not get fuel from
its own centroid. A place drawn as a node has no area and gets none of these.
A place whose own tags set the fact keeps its own value. A missing facility
says nothing, so the extract never sets these facts to false. The extract
record lists the facts it set this way in inside_facts, so the MapRoulette
tasks never present one as a tag on the place. The sync does not copy
inside_facts into places/.
"""

import shapely
from shapely import STRtree

from .common import KIND_GROUP

# amenity value -> fact key, for every kind of place.
INSIDE_AMENITIES = {"pub": "pub", "fuel": "fuel", "car_wash": "car_wash"}

# Facts a facility sets only on a place to stay, a rest area or a picnic site.
FACILITY_FACTS = frozenset({
    "toilets", "showers", "hot_water", "drinking_water", "dump_station", "bbq", "laundry",
    "kitchen", "picnic_tables", "playground", "power", "bins", "cabins",
})
# Facts set only on a place to stay.
OVERNIGHT_ONLY_FACTS = frozenset({"cabins"})
# Kinds outside the overnight group that take the facility facts.
FACILITY_KINDS = frozenset({"rest_area", "picnic_site"})

# Pairs for osmium.filter.TagFilter. pub, fuel, toilets, showers, drinking
# water and dump stations are places too, so they pass the place filter as well.
NEARBY_TAG_PAIRS = (
    *(("amenity", value) for value in INSIDE_AMENITIES),
    ("amenity", "toilets"), ("amenity", "shower"), ("amenity", "drinking_water"), ("amenity", "water_point"),
    ("man_made", "water_tap"), ("amenity", "sanitary_dump_station"), ("amenity", "bbq"), ("leisure", "firepit"),
    ("amenity", "washing_machine"), ("shop", "laundry"), ("amenity", "kitchen"), ("leisure", "picnic_table"),
    ("amenity", "shelter"), ("leisure", "playground"), ("amenity", "power_supply"), ("amenity", "waste_basket"),
    ("building", "cabin"),
)


def inside_facts(tags: dict) -> tuple[str, ...]:
    """The facts an object sets on a place it lies inside, in a fixed order (empty for none)."""
    amenity, leisure = tags.get("amenity", ""), tags.get("leisure", "")
    if amenity in INSIDE_AMENITIES:
        return (INSIDE_AMENITIES[amenity],)
    if {value.strip() for value in tags.get("access", "").split(";")} & {"private", "no"}:
        return ()
    facts = []
    if amenity == "toilets":
        facts.append("toilets")
        if tags.get("shower") in ("yes", "hot", "cold"):
            facts.append("showers")
        if tags.get("shower") == "hot":
            facts.append("hot_water")
    elif amenity == "shower":
        facts.append("showers")
        if tags.get("hot_water") == "yes":
            facts.append("hot_water")
    elif amenity in ("drinking_water", "water_point") and tags.get("drinking_water") != "no":
        facts.append("drinking_water")
    elif amenity == "sanitary_dump_station":
        facts.append("dump_station")
    elif amenity == "bbq":
        facts.append("bbq")
    elif amenity == "washing_machine":
        facts.append("laundry")
    elif amenity == "kitchen":
        facts.append("kitchen")
    elif amenity == "shelter" and tags.get("shelter_type") == "picnic_shelter":
        facts.append("picnic_tables")
    elif amenity == "power_supply":
        facts.append("power")
    elif amenity == "waste_basket":
        facts.append("bins")
    if tags.get("man_made") == "water_tap" and tags.get("drinking_water") == "yes" and "drinking_water" not in facts:
        facts.append("drinking_water")
    if leisure == "firepit" and tags.get("grate") == "yes" and "bbq" not in facts:
        facts.append("bbq")
    if leisure == "picnic_table" and "picnic_tables" not in facts:
        facts.append("picnic_tables")
    if leisure == "playground":
        facts.append("playground")
    if tags.get("shop") == "laundry" and "laundry" not in facts:
        facts.append("laundry")
    if tags.get("building") == "cabin":
        facts.append("cabins")
    return tuple(facts)


def takes_fact(fact: str, kind: str | None, group: str | None) -> bool:
    """Whether a place of this kind and group takes a fact from an object inside it."""
    if fact not in FACILITY_FACTS:
        return True
    if fact in OVERNIGHT_ONLY_FACTS:
        return group == "overnight"
    return group == "overnight" or kind in FACILITY_KINDS


class InsideFeatures:
    """The objects found in a read that set a fact on a place around them, as points."""

    def __init__(self) -> None:
        self.points: list[tuple[float, float]] = []  # (lon, lat)
        self.facts: list[tuple[str, ...]] = []
        self.keys: list[tuple[str, int]] = []
        self.tree: STRtree | None = None

    def add(self, facts: str | tuple[str, ...], lat: float, lon: float, key: tuple[str, int]) -> None:
        self.points.append((lon, lat))
        self.facts.append((facts,) if isinstance(facts, str) else tuple(facts))
        self.keys.append(key)
        self.tree = None

    def count(self, fact: str) -> int:
        return sum(fact in facts for facts in self.facts)

    def set_facts(self, record: dict, outline, key: tuple[str, int]) -> None:
        """Set the facts of the objects inside a place record whose area is outline (None for a node).

        The record's kind decides which facility facts it takes (takes_fact).
        """
        if outline is None or not self.points:
            return
        if self.tree is None:
            self.tree = STRtree(shapely.points(self.points))
        kind = record.get("kind")
        group = KIND_GROUP.get(kind)
        facts = record["facts"]
        for index in sorted(self.tree.query(outline, predicate="intersects")):
            if self.keys[index] == key:
                continue
            for fact in self.facts[index]:
                if fact not in facts and takes_fact(fact, kind, group):
                    facts[fact] = True
                    record.setdefault("inside_facts", []).append(fact)
