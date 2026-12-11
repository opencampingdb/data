"""Look up street addresses in G-NAF, Australia's Geocoded National Address File.

G-NAF is published quarterly by Geoscape Australia on data.gov.au as one zip
of pipe-separated files per state, under the Open G-NAF End User Licence
Agreement (CC BY 4.0 with a use restriction on sending mail). Open Camping DB
uses it only to check its own records: see pipeline.address_check.

The monthly Overture workflow downloads the newest zip with points in
GDA2020 (within a metre or so of WGS 84), found with zip_url() in the
dataset's data.gov.au listing (CKAN package_show):

    python -m pipeline.gnaf url package.json

lookup() streams four of each state's files straight out of the zip, so the
1.7 GB download is never unpacked, and keeps only the addresses asked for:

    STREET_LOCALITY          streets, by street name, type and suffix
    LOCALITY                 suburb and town names
    ADDRESS_DETAIL           addresses on those streets with the asked number
    ADDRESS_DEFAULT_GEOCODE  each kept address's point

Retired addresses are skipped. A number matches an address's first number
(with its suffix), any number in its first-to-last range, or its lot number
when the asked number is "Lot N".
"""

import argparse
import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

DATASET_ID = "19432f89-dc3a-4ef3-b943-5326ef1dbecc"
PACKAGE_URL = f"https://data.gov.au/data/api/3/action/package_show?id={DATASET_ID}"

# Street type words as addresses abbreviate them, and the full word G-NAF uses.
STREET_TYPES = {
    "al": "alley", "app": "approach", "arc": "arcade", "av": "avenue", "ave": "avenue", "bvd": "boulevard",
    "blvd": "boulevard", "bwy": "byway", "cct": "circuit", "ch": "chase", "cir": "circle", "cl": "close",
    "cnr": "corner", "cres": "crescent", "cr": "crescent", "crst": "crest", "ct": "court", "dr": "drive",
    "dve": "drive", "esp": "esplanade", "fwy": "freeway", "gdns": "gardens", "gr": "grove", "gve": "grove",
    "hts": "heights", "hwy": "highway", "ln": "lane", "pde": "parade", "pkwy": "parkway", "pl": "place",
    "prom": "promenade", "rd": "road", "rdg": "ridge", "rte": "route", "sq": "square", "st": "street",
    "tce": "terrace", "tr": "track", "trk": "track", "trl": "trail", "wy": "way",
}
# Street suffixes G-NAF stores as codes.
SUFFIXES = {"n": "north", "s": "south", "e": "east", "w": "west", "ex": "extension", "lr": "lower", "up": "upper"}

LOT = re.compile(r"^lot\s+(\S+)$", re.IGNORECASE)
NUMBER = re.compile(r"^(\d+)([a-z]?)$", re.IGNORECASE)


def street_key(street: str) -> str:
    """A street name in one spelling: lower case, words only, abbreviated types and suffixes in full."""
    words = re.sub(r"[^a-z0-9 ]", " ", street.lower().replace("'", "")).split()
    if len(words) > 2 and words[-1] in SUFFIXES:
        words[-1] = SUFFIXES[words[-1]]
        words[-2] = STREET_TYPES.get(words[-2], words[-2])
    elif len(words) > 1:
        words[-1] = STREET_TYPES.get(words[-1], words[-1])
    return " ".join(words)


def number_key(number: str) -> str | None:
    """A house number as G-NAF can match it: "12", "12a", "lot 7", or None for a range or anything else."""
    number = number.strip().lower()
    lot = LOT.match(number)
    if lot:
        return "lot " + lot.group(1)
    return number if NUMBER.match(number) else None


@dataclass(frozen=True)
class Address:
    """One G-NAF address on an asked street, with the asked number."""

    pid: str
    state: str
    street: str
    number: str
    locality: str
    postcode: str | None
    unit: bool
    lat: float
    lon: float
    geocode_type: str


def _rows(archive: zipfile.ZipFile, name: str):
    with archive.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline=""), delimiter="|")


def _member(archive: zipfile.ZipFile, state: str, table: str) -> str | None:
    suffix = f"/Standard/{state}_{table}_psv.psv"
    return next((n for n in archive.namelist() if n.endswith(suffix)), None)


def _numbers(row: dict) -> set[str]:
    """The number keys an ADDRESS_DETAIL row answers to."""
    keys = set()
    first, last = row.get("NUMBER_FIRST") or "", row.get("NUMBER_LAST") or ""
    if first:
        keys.add(first + (row.get("NUMBER_FIRST_SUFFIX") or "").lower())
        if last and first.isdigit() and last.isdigit() and 0 < int(last) - int(first) <= 50:
            keys.update(str(n) for n in range(int(first), int(last) + 1))
    if row.get("LOT_NUMBER"):
        keys.add("lot " + row["LOT_NUMBER"].lower() + (row.get("LOT_NUMBER_SUFFIX") or "").lower())
    return keys


def lookup(path, wanted: set[tuple[str, str, str]]) -> dict[tuple[str, str, str], list[Address]]:
    """Every current G-NAF address for each asked (state, street_key, number_key), by key.

    The street and number keys are street_key() and number_key() of the asked
    address. A key G-NAF does not hold is missing from the result.
    """
    found: dict[tuple[str, str, str], list[Address]] = {}
    with zipfile.ZipFile(path) as archive:
        for state in sorted({key[0] for key in wanted}):
            numbers_asked: dict[str, set[str]] = {}
            for key in wanted:
                if key[0] == state:
                    numbers_asked.setdefault(key[1], set()).add(key[2])
            names = {t: _member(archive, state, t) for t in ("STREET_LOCALITY", "LOCALITY", "ADDRESS_DETAIL", "ADDRESS_DEFAULT_GEOCODE")}
            if not all(names.values()):
                continue
            streets = {}
            for row in _rows(archive, names["STREET_LOCALITY"]):
                if row.get("DATE_RETIRED"):
                    continue
                key = street_key(" ".join(p for p in (row["STREET_NAME"], row.get("STREET_TYPE_CODE") or "", row.get("STREET_SUFFIX_CODE") or "") if p))
                if key in numbers_asked:
                    streets[row["STREET_LOCALITY_PID"]] = key
            if not streets:
                continue
            localities = {row["LOCALITY_PID"]: row["LOCALITY_NAME"] for row in _rows(archive, names["LOCALITY"])}
            details = {}
            for row in _rows(archive, names["ADDRESS_DETAIL"]):
                street = streets.get(row["STREET_LOCALITY_PID"])
                if street is None or row.get("DATE_RETIRED"):
                    continue
                for number in _numbers(row) & numbers_asked[street]:
                    details.setdefault(row["ADDRESS_DETAIL_PID"], []).append((number, street, row))
            if not details:
                continue
            for row in _rows(archive, names["ADDRESS_DEFAULT_GEOCODE"]):
                pid = row["ADDRESS_DETAIL_PID"]
                if pid not in details or not row.get("LATITUDE") or not row.get("LONGITUDE"):
                    continue
                for number, street, detail in details[pid]:
                    found.setdefault((state, street, number), []).append(Address(
                        pid=pid,
                        state=state,
                        street=street,
                        number=number,
                        locality=localities.get(detail["LOCALITY_PID"], ""),
                        postcode=detail.get("POSTCODE") or None,
                        unit=bool(detail.get("FLAT_NUMBER") or detail.get("LEVEL_NUMBER")),
                        lat=float(row["LATITUDE"]),
                        lon=float(row["LONGITUDE"]),
                        geocode_type=row.get("GEOCODE_TYPE_CODE") or "",
                    ))
    for addresses in found.values():
        addresses.sort(key=lambda a: a.pid)
    return found


def zip_url(package: dict) -> str:
    """The download URL of the newest G-NAF zip with GDA2020 points in a package_show answer."""
    resources = [
        r for r in package["result"]["resources"]
        if (r.get("format") or "").upper() == "ZIP" and "GDA2020" in (r.get("name") or "").upper() and r.get("url")
    ]
    if not resources:
        raise ValueError("the G-NAF listing has no GDA2020 zip")
    return max(resources, key=lambda r: r.get("created") or "")["url"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the newest G-NAF GDA2020 zip's URL from a data.gov.au package_show answer.")
    parser.add_argument("command", choices=["url"])
    parser.add_argument("package", type=Path, help=f"the JSON answer of {PACKAGE_URL}")
    args = parser.parse_args(argv)
    print(zip_url(json.loads(args.package.read_text())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
