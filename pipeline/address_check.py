"""Check Overture addresses and locations against G-NAF.

Overture gives some places a street address whose suburb is the nearest city
("Sydney" for a place in Stanhope Gardens), and a location that can sit far
from the place's own address. This module looks each such address up in
G-NAF (pipeline.gnaf) and:

    corrected_address  gives the address the suburb G-NAF names for it. Only
                       an address with a house number, a state and a
                       postcode is corrected, and only when its G-NAF
                       addresses with that postcode all lie in one suburb
                       and within SPREAD_M of each other.
    pin_check          compares a location that came from Overture with the
                       address's G-NAF point. A location more than
                       PIN_AGREES_M away is listed for a person to check.
                       Nothing is moved: G-NAF places a rural property or a
                       large park at the middle of its land parcel, which can
                       be well away from the camp or the entrance.

The address's G-NAF point is its street address, not a unit in it: the
addresses without a unit or level number when there are any, otherwise all
of them, and the mean of their points. Addresses whose bounding box is more
than SPREAD_M across are ambiguous and are left alone.

pipeline.overture runs both in the monthly import when given --gnaf. The
command line runs them over the records in places/ as they are:

    python -m pipeline.address_check --gnaf g-naf.zip --root . \\
        [--report address-check.md] [--now 2026-12-11T00:00:00Z]

It writes the corrected records and overture/pin_checks.ndjson.
"""

from __future__ import annotations

import argparse
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from . import gnaf
from .common import OVERTURE, dump_line, dump_record, load_places, place_path, write_text

PIN_AGREES_M = 150
PIN_FAR_M = 1000
SPREAD_M = 300
SUBURBS_LISTED = 50
EARTH_RADIUS_M = 6_371_008.8
PIN_CHECKS_FILE = Path("overture") / "pin_checks.ndjson"

Lookup = Callable[[set], dict]


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great circle distance on the sphere of mean radius EARTH_RADIUS_M."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def address_key(address: dict | None) -> tuple[str, str, str] | None:
    """The G-NAF lookup key (state, street_key, number_key) of an address fact, or None."""
    if not address or not address.get("state") or not address.get("street") or not address.get("housenumber"):
        return None
    number = gnaf.number_key(address["housenumber"])
    return (address["state"], gnaf.street_key(address["street"]), number) if number else None


SMALL_WORDS = frozenset({"of", "and"})
# Names written with a lower-case letter after a hyphen or apostrophe.
HYPHENATED = {"kuring-gai": "Kuring-gai", "ku-ring-gai": "Ku-ring-gai", "coot-tha": "Coot-tha", "k'gari": "K'gari"}


def locality_name(name: str) -> str:
    """A G-NAF locality name (upper case) in title case: STANHOPE GARDENS -> Stanhope Gardens, MCKINNON -> McKinnon,
    VALE OF CLWYDD -> Vale of Clwydd, BRIGHTON-LE-SANDS -> Brighton-Le-Sands, MOUNT KURING-GAI -> Mount Kuring-gai,
    O'CONNOR -> O'Connor, CAMEL'S HUMP -> Camel's Hump (as Australian place names are written)."""
    def word(w: str, first: bool) -> str:
        w = w.lower()
        if not first and w in SMALL_WORDS:
            return w
        if w in HYPHENATED:
            return HYPHENATED[w]
        w = "-".join(p[:1].upper() + p[1:] for p in w.split("-"))
        w = re.sub(r"([(.])([a-z])", lambda m: m.group(1) + m.group(2).upper(), w)
        w = re.sub(r"(?<![A-Za-z])([A-Za-z])'([a-z])", lambda m: m.group(1).upper() + "'" + m.group(2).upper(), w)
        return w[:2] + w[2:3].upper() + w[3:] if w.startswith("Mc") and len(w) > 3 else w
    return " ".join(word(w, i == 0) for i, w in enumerate(name.split()))


@dataclass(frozen=True)
class Point:
    """The G-NAF point of one street address, and its suburb (None when its addresses name more than one)."""

    lat: float
    lon: float
    locality: str | None


def street_point(addresses: list, postcode: str | None) -> Point | None:
    """The G-NAF point of an address from its G-NAF addresses, or None when there is none or it is ambiguous.

    With a postcode, only the addresses with that postcode count.
    """
    if postcode:
        addresses = [a for a in addresses if a.postcode == postcode]
    if not addresses:
        return None
    street = [a for a in addresses if not a.unit] or addresses
    # Spread: the diagonal of the addresses' bounding box.
    if metres(min(a.lat for a in street), min(a.lon for a in street), max(a.lat for a in street), max(a.lon for a in street)) > SPREAD_M:
        return None
    localities = {a.locality for a in street}
    return Point(
        lat=sum(a.lat for a in street) / len(street),
        lon=sum(a.lon for a in street) / len(street),
        locality=locality_name(localities.pop()) if len(localities) == 1 else None,
    )


def corrected_address(address: dict, found: dict) -> dict | None:
    """The address with the suburb G-NAF names for it, or None when there is nothing to correct."""
    key = address_key(address)
    if not key or not address.get("postcode") or key not in found:
        return None
    point = street_point(found[key], address["postcode"])
    if not point or not point.locality or (address.get("suburb") or "").lower() == point.locality.lower():
        return None
    return {**address, "suburb": point.locality}


def pin_check(record: dict, found: dict) -> dict | None:
    """How far a location that came from Overture is from its address's G-NAF point, or None when it can't be checked.

    {"place", "name", "kind", "address", "location", "gnaf", "distance_m"},
    with distance_m rounded to the nearest 10 m.
    """
    if (record.get("fact_sources") or {}).get("location") != OVERTURE or not record.get("location"):
        return None
    address = (record.get("facts") or {}).get("address")
    key = address_key(address)
    if not key or key not in found:
        return None
    point = street_point(found[key], address.get("postcode"))
    if not point:
        return None
    location = record["location"]
    return {
        "place": record["id"],
        "name": record.get("name"),
        "kind": record["kind"],
        "address": address,
        "location": location,
        "gnaf": {"lat": round(point.lat, 6), "lon": round(point.lon, 6)},
        "distance_m": int(round(metres(location["lat"], location["lon"], point.lat, point.lon), -1)),
    }


def overture_address(record: dict) -> dict | None:
    """The record's address fact when it came from Overture."""
    if (record.get("fact_sources") or {}).get("address") != OVERTURE:
        return None
    return (record.get("facts") or {}).get("address")


def wanted_keys(addresses: Iterable[dict | None]) -> set[tuple[str, str, str]]:
    """The G-NAF lookup keys of the addresses."""
    return {key for key in map(address_key, addresses) if key}


def pin_checks(places: dict[str, dict], found: dict) -> list[dict]:
    """Every location from Overture more than PIN_AGREES_M from its address's G-NAF point, by place id."""
    checks = (pin_check(record, found) for _, record in sorted(places.items()) if record.get("status") != "merged")
    return [check for check in checks if check and check["distance_m"] > PIN_AGREES_M]


def address_line(address: dict) -> str:
    street = " ".join(p for p in (address.get("housenumber"), address.get("street")) if p)
    town = " ".join(p for p in (address.get("suburb"), address.get("state"), address.get("postcode")) if p)
    return ", ".join(p for p in (street, town) if p)


def render_pin_checks(checks: list[dict], checked: int) -> str:
    """The report section on locations from Overture that are away from their address."""
    far = sorted((c for c in checks if c["distance_m"] > PIN_FAR_M), key=lambda c: (-c["distance_m"], c["place"]))
    lines = [
        "## Locations away from their address\n",
        f"{checked} places with a location from Overture have an address G-NAF knows. "
        f"{len(checks)} are more than {PIN_AGREES_M} m from it and {len(far)} more than {PIN_FAR_M / 1000:g} km. "
        f"None was moved: a rural property's or a large park's G-NAF point is the middle of its land, "
        f"which can be well away from the camp. They are all in {PIN_CHECKS_FILE.as_posix()}.\n",
    ]
    if far:
        lines.append("| Place | Kind | Address | Apart |\n|---|---|---|---|")
        lines += [
            f"| {c['name'] or c['place']} (`{c['place']}`) | {c['kind']} | {address_line(c['address'])} "
            f"| {c['distance_m'] / 1000:.1f} km |"
            for c in far
        ]
        lines.append("")
    return "\n".join(lines) + "\n"


def render_suburbs(changes: list[dict]) -> str:
    """The report section on suburbs corrected from G-NAF."""
    if not changes:
        return ""
    listed = sorted(changes, key=lambda c: c["place"])[:SUBURBS_LISTED]
    rows = [f"| `{c['place']}` | {c['previous'] or 'none'} | {c['suburb']} |" for c in listed]
    more = f"\nAnd {len(changes) - len(listed)} more, not listed here.\n" if len(changes) > len(listed) else ""
    return (
        "## Suburbs corrected from G-NAF\n\n"
        f"{len(changes)} Overture addresses named another suburb or a city where G-NAF names the suburb.\n\n"
        "| Place | Overture | G-NAF |\n|---|---|---|\n" + "\n".join(rows) + "\n" + more + "\n"
    )


def check_places(places: dict[str, dict], lookup: Lookup, now: str) -> tuple[dict[str, dict], list[dict], list[dict], int]:
    """Correct the suburbs of Overture addresses in places and check the Overture locations.

    Returns the changed records by id, the suburb changes ({place, previous,
    suburb}), the pin checks (pin_checks) and how many Overture locations
    could be checked.
    """
    live = {pid: r for pid, r in places.items() if r.get("status") != "merged"}
    found = lookup(wanted_keys(overture_address(r) for r in live.values())
                   | wanted_keys((r.get("facts") or {}).get("address") for r in live.values()
                                 if (r.get("fact_sources") or {}).get("location") == OVERTURE))
    changed, suburbs = {}, []
    for pid, record in sorted(live.items()):
        address = overture_address(record)
        fixed = corrected_address(address, found) if address else None
        if not fixed:
            continue
        new = {**record, "facts": {**record["facts"], "address": fixed},
               "fact_dates": {**record.get("fact_dates", {}), "address": now}}
        new["updated"] = max(now, record.get("updated") or now)
        changed[pid] = new
        suburbs.append({"place": pid, "previous": address.get("suburb"), "suburb": fixed["suburb"]})
    final = {**live, **changed}
    checked = sum(1 for r in final.values() if pin_check(r, found))
    return changed, suburbs, pin_checks(final, found), checked


def write_pin_checks(root: Path, checks: list[dict]) -> None:
    write_text(root / PIN_CHECKS_FILE, "".join(dump_line(check) + "\n" for check in checks))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gnaf", type=Path, required=True, help="the G-NAF zip from data.gov.au")
    parser.add_argument("--root", type=Path, default=Path("."), help="data repository root")
    parser.add_argument("--report", type=Path, help="also write a Markdown report here")
    parser.add_argument("--now", help="the run time, UTC (default: today at 00:00:00Z)")
    args = parser.parse_args(argv)
    now = args.now or time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime())
    changed, suburbs, checks, checked = check_places(load_places(args.root), lambda keys: gnaf.lookup(args.gnaf, keys), now)
    for pid, record in changed.items():
        write_text(place_path(args.root, pid), dump_record(record))
    write_pin_checks(args.root, checks)
    if args.report:
        write_text(args.report, render_suburbs(suburbs) + render_pin_checks(checks, checked))
    print(f"{len(suburbs)} suburbs corrected, {len(checks)} of {checked} Overture locations more than {PIN_AGREES_M} m from their address")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
