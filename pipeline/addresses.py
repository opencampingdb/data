"""A full street address for every place: suburb, state and postcode always, a number and street where the place has one.

The address file (addresses/gnaf.ndjson) holds, for every live place whose
location lies in an Australian suburb or locality, what official data says
its address is. The release completes each record's address fact from it
(with_address). The file is built from two quarterly datasets Geoscape
Australia publishes on data.gov.au:

    Suburb/locality boundaries  Geoscape Administrative Boundaries, one zip
                                per state (CC BY 4.0). The suburb the place's
                                location lies in gives the suburb and state.
    G-NAF                       the Geocoded National Address File (CC BY 4.0
                                with a use restriction on sending mail, see
                                NOTICE). It gives the postcode and, where the
                                place sits on a numbered property, the number
                                and street.

Build it with:

    python -m pipeline.addresses --gnaf g-naf.zip --localities DIR --root . \\
        [--geometry geometry.ndjson] [--report addresses.md]

DIR holds the nine state locality zips (*_loc_gda2020.zip), which
`python -m pipeline.addresses urls` lists from data.gov.au's package_search
answer. Each line of the file:

    {"place": id, "lat": ..., "lon": ..., "suburb": ..., "state": ...,
     "postcode": ..., "housenumber": ..., "street": ...,
     "matched": "outline" | "point"}

with lat and lon the place's location when the line was built

with postcode only when G-NAF knows one for the suburb, and housenumber,
street and matched only when the place sits on one G-NAF address, whose
own suburb and postcode then replace those of the outline the place lies in:

    outline  the place is an area (the geometry sidecar) and exactly one
             street address lies inside it
    point    the place is a point of a group that has premises (POINT_GROUPS)
             and its nearest street address is within POINT_MATCH_M, with no
             other street address within POINT_CLEAR_M of that distance

A number is never guessed: a bush camp, a rest area or a lookout with no
address of its own gets the suburb, state and postcode only. Units and
levels (G-NAF's flat and level numbers) are left out, as are alias
addresses and addresses without a number. An ACT district, which overlaps
the suburbs, is the suburb only of a place in no suburb.

The postcode is the one on the G-NAF street addresses of the place's suburb.
A suburb with addresses under more than one postcode takes the postcode of
the nearest of them within NEAR_CELLS, else its most common one (ties to the
lowest).

with_address() puts the file's answer into a released record, unless the
place has moved more than POINT_MATCH_M since the line was built:

- No address: the file's address, with the source gnaf.
- An address from Overture on the street of the G-NAF address the place
  sits on: suburb, state and postcode become the file's. Overture often
  gives the nearest city ("Gold Coast" for Kirra). An Overture address on
  another street is treated as any other source below: its pin may be far
  from its address, so the suburb at the pin is no evidence against it.
- An address from any other source (osm, feedback, contributed, owner,
  community_report): its values stay. A missing suburb is filled. A missing
  state, postcode or number is filled only when the address has no suburb or
  the same suburb as the file, so the parts always belong together, and a
  number only onto the same street (or with its street, when the address
  has neither street nor place).
"""

import argparse
import collections
import csv
import io
import json
import math
import sys
import zipfile
from array import array
from pathlib import Path

import shapefile
from shapely import STRtree
from shapely.geometry import Point, shape

from .address_check import locality_name
from .gnaf import street_key
from .common import GNAF, OVERTURE, dump_line, load_places, write_text
from .geometry import Geometry, load_geometry, osm_ref

ADDRESS_FILE = Path("addresses") / "gnaf.ndjson"
STATES = ("ACT", "NSW", "NT", "OT", "QLD", "SA", "TAS", "VIC", "WA")
RELEASED_STATES = frozenset({"ACT", "NSW", "NT", "QLD", "SA", "TAS", "VIC", "WA"})
CELL = 0.01  # degrees, about 1.1 km of latitude
NEAR_CELLS = 1  # cells around a place searched for addresses
POINT_MATCH_M = 25
POINT_CLEAR_M = 10
POINT_GROUPS = frozenset({"overnight", "services", "emergency"})
EARTH_RADIUS_M = 6_371_008.8
PACKAGE_SEARCH = (
    "https://data.gov.au/data/api/3/action/package_search?rows=20"
    "&q=%22Suburb%2FLocality%20Boundaries%20-%20Geoscape%20Administrative%20Boundaries%22"
)
STREET_SUFFIXES = {
    "N": "North", "S": "South", "E": "East", "W": "West", "NE": "North East", "NW": "North West",
    "SE": "South East", "SW": "South West", "CN": "Central", "EX": "Extension", "LR": "Lower",
    "UP": "Upper", "IN": "Inner", "OF": "Off", "ON": "On", "DE": "Deviation",
}


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great circle distance in metres, on the sphere of mean radius EARTH_RADIUS_M (equirectangular, fine within a few km)."""
    p = math.pi / 180
    x = (lon2 - lon1) * p * math.cos((lat1 + lat2) / 2 * p)
    return EARTH_RADIUS_M * math.hypot(x, (lat2 - lat1) * p)


def cell(lat: float, lon: float) -> tuple[int, int]:
    return (math.floor(lat / CELL), math.floor(lon / CELL))


def cells_near(lat: float, lon: float):
    cy, cx = cell(lat, lon)
    for dy in range(-NEAR_CELLS, NEAR_CELLS + 1):
        for dx in range(-NEAR_CELLS, NEAR_CELLS + 1):
            yield (cy + dy, cx + dx)


def street_name(name: str, kind: str, suffix: str) -> str:
    """A G-NAF street (upper case) as it is written: CHARLOTTE, STREET -> Charlotte Street."""
    words = [locality_name(name)]
    if kind:
        words.append(locality_name(kind))
    if suffix:
        words.append(STREET_SUFFIXES.get(suffix.upper(), locality_name(suffix)))
    return " ".join(words)


def house_number(row: dict) -> str | None:
    """The address's number as written: 12, 12A, 12-14, or Lot 7 when it has only a lot number."""
    first = row.get("NUMBER_FIRST") or ""
    if first:
        number = first + (row.get("NUMBER_FIRST_SUFFIX") or "")
        if row.get("NUMBER_LAST"):
            number += "-" + row["NUMBER_LAST"] + (row.get("NUMBER_LAST_SUFFIX") or "")
        return number
    if row.get("LOT_NUMBER"):
        return "Lot " + row["LOT_NUMBER"] + (row.get("LOT_NUMBER_SUFFIX") or "")
    return None


# ------------------------------------------------------------------ the data


class Localities:
    """Suburb and locality outlines, by the point they contain."""

    def __init__(self, outlines: list, info: list[tuple[str, str, str]], district: list[bool] | None = None):
        self.outlines = outlines
        self.info = info  # (LOC_PID, name, state)
        self.district = district or [False] * len(info)
        self.tree = STRtree(outlines) if outlines else None
        self.by_pid = {pid: (pid, name, state) for pid, name, state in info}

    def at(self, lat: float, lon: float) -> tuple[str, str, str] | None:
        """(LOC_PID, name, state) of the locality the point lies in.

        A suburb wins over an ACT district, which overlaps the suburbs and is
        the locality only of rural land outside them. Otherwise the lowest
        LOC_PID wins where outlines overlap.
        """
        if self.tree is None:
            return None
        hits = self.tree.query(Point(lon, lat), predicate="intersects")
        best = min(((self.district[i], self.info[i]) for i in hits), default=None)
        return best[1] if best else None


def read_localities(directory: Path) -> Localities:
    """Every *_loc_gda2020.zip in directory: a shapefile of localities with LOC_PID, LOC_NAME and STATE."""
    outlines, info, district = [], [], []
    for path in sorted(Path(directory).glob("*_loc_gda2020.zip")):
        with zipfile.ZipFile(path) as archive:
            base = next(n for n in archive.namelist() if n.lower().endswith(".shp"))[:-4]
            reader = shapefile.Reader(
                shp=io.BytesIO(archive.read(base + ".shp")),
                dbf=io.BytesIO(archive.read(base + ".dbf")),
                shx=io.BytesIO(archive.read(base + ".shx")),
            )
            for item in reader.iterShapeRecords():
                record = item.record.as_dict()
                geometry = shape(item.shape.__geo_interface__)
                if geometry.is_empty:
                    continue
                outlines.append(geometry)
                info.append((record["LOC_PID"], record["LOC_NAME"].strip(), record["STATE"].strip()))
                district.append(str(record.get("LOC_CLASS") or "").strip().lower() == "district")
    return Localities(outlines, info, district)


class Addresses:
    """G-NAF street addresses near the places, in a grid, and each locality's postcodes."""

    def __init__(self):
        self.lat = array("d")
        self.lon = array("d")
        self.number: list[str | None] = []
        self.street: list[str | None] = []
        self.locality: list[str] = []
        self.postcode: list[str] = []
        self.grid: dict[tuple[int, int], list[int]] = collections.defaultdict(list)
        self.postcodes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    def add(self, lat, lon, number, street, locality, postcode) -> None:
        index = len(self.number)
        self.lat.append(lat)
        self.lon.append(lon)
        self.number.append(number)
        self.street.append(street)
        self.locality.append(locality)
        self.postcode.append(postcode)
        self.grid[cell(lat, lon)].append(index)

    def near(self, lat: float, lon: float):
        for c in cells_near(lat, lon):
            yield from self.grid.get(c, ())

    def within(self, bounds: tuple[float, float, float, float]):
        """Addresses in the cells covering (min lon, min lat, max lon, max lat)."""
        (y0, x0), (y1, x1) = cell(bounds[1], bounds[0]), cell(bounds[3], bounds[2])
        for cy in range(y0, y1 + 1):
            for cx in range(x0, x1 + 1):
                yield from self.grid.get((cy, cx), ())


def _rows(archive: zipfile.ZipFile, state: str, table: str):
    suffix = f"/{state}_{table}_psv.psv"
    member = next((n for n in archive.namelist() if n.endswith(suffix) and "/Standard/" in n), None)
    if member is None:
        return
    with archive.open(member) as handle:
        yield from csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8", newline=""), delimiter="|")


def read_addresses(path: Path, wanted: set[tuple[int, int]]) -> Addresses:
    """The G-NAF zip's current street addresses in the wanted cells, and every locality's postcodes.

    Units and levels (a flat or level number) are left out of the grid, so a
    place matches its building's street address, never one flat in it.
    """
    found = Addresses()
    with zipfile.ZipFile(path) as archive:
        for state in STATES:
            points = {}
            for row in _rows(archive, state, "ADDRESS_DEFAULT_GEOCODE"):
                lat, lon = float(row["LATITUDE"]), float(row["LONGITUDE"])
                if cell(lat, lon) in wanted:
                    points[row["ADDRESS_DETAIL_PID"]] = (lat, lon)
            streets = {}
            for row in _rows(archive, state, "STREET_LOCALITY"):
                if row.get("DATE_RETIRED"):
                    continue
                streets[row["STREET_LOCALITY_PID"]] = street_name(row["STREET_NAME"], row.get("STREET_TYPE_CODE") or "", row.get("STREET_SUFFIX_CODE") or "")
            for row in _rows(archive, state, "ADDRESS_DETAIL"):
                if row.get("DATE_RETIRED"):
                    continue
                postcode = row.get("POSTCODE") or ""
                if postcode:
                    found.postcodes[row["LOCALITY_PID"]][postcode] += 1
                point = points.get(row["ADDRESS_DETAIL_PID"])
                if point is None or row.get("FLAT_NUMBER") or row.get("LEVEL_NUMBER") or row.get("ALIAS_PRINCIPAL") == "A":
                    continue
                found.add(point[0], point[1], house_number(row), streets.get(row.get("STREET_LOCALITY_PID") or ""), row["LOCALITY_PID"], postcode)
    return found


# ------------------------------------------------------------------ one place


def postcode_for(lat: float, lon: float, locality: str, addresses: Addresses) -> str | None:
    counts = addresses.postcodes.get(locality)
    if not counts:
        return None
    if len(counts) == 1:
        return next(iter(counts))
    best = None
    for i in addresses.near(lat, lon):
        if addresses.locality[i] != locality or not addresses.postcode[i]:
            continue
        d = metres(lat, lon, addresses.lat[i], addresses.lon[i])
        if best is None or (d, addresses.postcode[i]) < best:
            best = (d, addresses.postcode[i])
    if best:
        return best[1]
    top = max(counts.values())
    return min(p for p, n in counts.items() if n == top)


def street_address(record: dict, outline, addresses: Addresses) -> tuple[str, str, str, int] | None:
    """(housenumber, street, matched, index) of the one G-NAF street address the place sits on, or None.

    index is one of the matching addresses, for its locality and postcode.
    """
    lat, lon = record["location"]["lat"], record["location"]["lon"]
    if outline is not None and outline.geom_type in ("Polygon", "MultiPolygon"):
        candidates = [i for i in addresses.within(outline.bounds) if addresses.number[i] and addresses.street[i]]
        inside = {}
        for i in candidates:
            if outline.covers(Point(addresses.lon[i], addresses.lat[i])):
                inside.setdefault((addresses.number[i], addresses.street[i]), i)
        if len(inside) == 1:
            (number, street), index = inside.popitem()
            return number, street, "outline", index
        return None
    if record.get("group") not in POINT_GROUPS:
        return None
    candidates = [i for i in addresses.near(lat, lon) if addresses.number[i] and addresses.street[i]]
    by_distance = sorted((metres(lat, lon, addresses.lat[i], addresses.lon[i]), addresses.number[i], addresses.street[i], i) for i in candidates)
    if not by_distance or by_distance[0][0] > POINT_MATCH_M:
        return None
    nearest = by_distance[0]
    for d, number, street, _ in by_distance[1:]:
        if d > nearest[0] + POINT_CLEAR_M:
            break
        if (number, street) != (nearest[1], nearest[2]):
            return None
    return nearest[1], nearest[2], "point", nearest[3]


def address_entry(record: dict, localities: Localities, addresses: Addresses, geometry: Geometry) -> dict | None:
    """The address file's line for one record, or None when its location lies in no Australian suburb."""
    lat, lon = record["location"]["lat"], record["location"]["lon"]
    found = localities.at(lat, lon)
    if found is None or found[2] not in RELEASED_STATES:
        return None
    pid, name, state = found
    entry = {"place": record["id"], "lat": round(lat, 6), "lon": round(lon, 6), "suburb": name, "state": state}
    postcode = postcode_for(lat, lon, pid, addresses)
    if postcode:
        entry["postcode"] = postcode
    ref = osm_ref(record)
    outline = geometry.areas.get(ref) if ref else None
    street = street_address(record, outline, addresses)
    if street:
        number, street_text, matched, index = street
        entry["housenumber"], entry["street"], entry["matched"] = number, street_text, matched
        own = localities.by_pid.get(addresses.locality[index])
        if own and own[2] in RELEASED_STATES:
            entry["suburb"], entry["state"] = own[1], own[2]
        if addresses.postcode[index]:
            entry["postcode"] = addresses.postcode[index]
        elif own and own[0] != pid:
            entry.pop("postcode", None)
    return entry


def build(places: dict[str, dict], localities: Localities, addresses: Addresses, geometry: Geometry) -> list[dict]:
    lines = []
    for place_id in sorted(places):
        record = places[place_id]
        if record.get("status") == "merged" or not record.get("location"):
            continue
        entry = address_entry(record, localities, addresses, geometry)
        if entry:
            lines.append(entry)
    return lines


def wanted_cells(places: dict[str, dict], geometry: Geometry | None = None) -> set[tuple[int, int]]:
    """The grid cells around every live place, and every cell its outline covers."""
    cells = set()
    for record in places.values():
        if record.get("status") != "merged" and record.get("location"):
            cells.update(cells_near(record["location"]["lat"], record["location"]["lon"]))
            ref = osm_ref(record)
            outline = geometry.areas.get(ref) if geometry and ref else None
            if outline is not None:
                b = outline.bounds
                (y0, x0), (y1, x1) = cell(b[1], b[0]), cell(b[3], b[2])
                cells.update((cy, cx) for cy in range(y0, y1 + 1) for cx in range(x0, x1 + 1))
    return cells


# ------------------------------------------------------------------ the release


def load_address_file(root: Path) -> dict[str, dict]:
    path = Path(root) / ADDRESS_FILE
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {line["place"]: line for line in map(json.loads, filter(str.strip, f))}


AREA_PARTS = ("suburb", "state", "postcode")


def moved(record: dict, entry: dict) -> bool:
    """Whether the place moved more than POINT_MATCH_M since its address file line was built."""
    if "lat" not in entry:
        return True
    location = record.get("location") or {}
    if "lat" not in location:
        return True
    return metres(location["lat"], location["lon"], entry["lat"], entry["lon"]) > POINT_MATCH_M


def same_street(address: dict, entry: dict) -> bool:
    """Whether the address names the street of the G-NAF address the place sits on."""
    return bool(address.get("street") and entry.get("street")) and street_key(address["street"]) == street_key(entry["street"])


def with_address(record: dict, entry: dict | None) -> dict:
    """The record as released, its address completed from its address file line (see the module docstring).

    Returns a new record when the address changes, else the same record. The record passed in is not changed.
    """
    if not entry or moved(record, entry):
        return record
    facts = record.get("facts") or {}
    sources = record.get("fact_sources") or {}
    address = facts.get("address")
    source = sources.get("address")
    if not address:
        new = {k: entry[k] for k in ("housenumber", "street", *AREA_PARTS) if entry.get(k)}
        source = GNAF
    elif source == OVERTURE and same_street(address, entry):
        new = {k: v for k, v in address.items() if k not in AREA_PARTS}
        new.update({k: entry[k] for k in AREA_PARTS if entry.get(k)})
    else:
        new = dict(address)
        same_suburb = not address.get("suburb") or address["suburb"].casefold() == entry["suburb"].casefold()
        if not new.get("suburb"):
            new["suburb"] = entry["suburb"]
        if same_suburb and entry.get("housenumber") and not new.get("housenumber") and not new.get("unit"):
            if not new.get("street") and not new.get("place"):
                new["housenumber"], new["street"] = entry["housenumber"], entry["street"]
            elif same_street(new, entry):
                new["housenumber"] = entry["housenumber"]
        for k in ("state", "postcode"):
            if not new.get(k) and entry.get(k) and same_suburb:
                new[k] = entry[k]
    order = ("unit", "housenumber", "street", "place", *AREA_PARTS)
    new = {k: new[k] for k in order if k in new}
    if new == address and source == sources.get("address"):
        return record
    released = dict(record)
    released["facts"] = {**facts, "address": new}
    released["fact_sources"] = {**sources, "address": source}
    return released


# ------------------------------------------------------------------ report


def render_report(lines: list[dict], places: dict[str, dict]) -> str:
    live = [r for r in places.values() if r.get("status") != "merged"]
    by_group = collections.Counter(r.get("group") for r in live)
    entries = {e["place"]: e for e in lines}
    full_now = collections.Counter()
    full_after = collections.Counter()
    for r in live:
        g = r.get("group")
        a = (r.get("facts") or {}).get("address") or {}
        if all(a.get(k) for k in ("housenumber", "street", *AREA_PARTS)):
            full_now[g] += 1
        b = (with_address(r, entries.get(r["id"])).get("facts") or {}).get("address") or {}
        if all(b.get(k) for k in ("housenumber", "street", *AREA_PARTS)):
            full_after[g] += 1
    rows = ["| Group | Places | Suburb, state and postcode | Street number (G-NAF) | Full address before | Full address after |", "|---|---|---|---|---|---|"]
    for g, n in by_group.most_common():
        ids = {r["id"] for r in live if r.get("group") == g}
        area = sum(1 for i in ids if entries.get(i, {}).get("postcode"))
        numbered = sum(1 for i in ids if entries.get(i, {}).get("housenumber"))
        rows.append(f"| {g} | {n} | {area} | {numbered} | {full_now[g]} | {full_after[g]} |")
    return "## Addresses\n\n" + "\n".join(rows) + "\n"


def locality_zip_urls(answer: dict) -> list[str]:
    """The GDA2020 shapefile zip of each state's locality boundaries, from data.gov.au's package_search answer."""
    urls = []
    for package in answer["result"]["results"]:
        if "Suburb/Locality Boundaries" not in package.get("title", ""):
            continue
        zips = [
            r for r in package.get("resources", [])
            if (r.get("format") or "").upper() == "ZIP" and "GDA2020" in (r.get("name") or "").upper() and r.get("url")
        ]
        if zips:
            urls.append(max(zips, key=lambda r: r.get("created") or "")["url"])
    return sorted(urls)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build addresses/gnaf.ndjson from G-NAF and the suburb boundaries.")
    sub = parser.add_subparsers(dest="command")
    urls = sub.add_parser("urls", help="print the state locality zips' URLs from a package_search answer")
    urls.add_argument("answer", type=Path, help="the JSON answer of PACKAGE_SEARCH")
    parser.add_argument("--gnaf", type=Path, help="the G-NAF zip")
    parser.add_argument("--localities", type=Path, help="the folder of state locality zips")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--geometry", type=Path, help="the geometry sidecar (pipeline.extract --geometry), for outlines")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "urls":
        print("\n".join(locality_zip_urls(json.loads(args.answer.read_text()))))
        return 0
    if not args.gnaf or not args.localities:
        parser.error("--gnaf and --localities are needed")
    places = load_places(args.root)
    localities = read_localities(args.localities)
    if not localities.info:
        print("no locality zips found", file=sys.stderr)
        return 1
    geometry = load_geometry(args.geometry)
    addresses = read_addresses(args.gnaf, wanted_cells(places, geometry))
    lines = build(places, localities, addresses, geometry)
    path = args.root / ADDRESS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "".join(dump_line(line) + "\n" for line in lines))
    report = render_report(lines, places)
    if args.report:
        write_text(args.report, report)
    print(f"{len(lines)} places have an address line, {sum(1 for l in lines if l.get('housenumber'))} with a street number")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
