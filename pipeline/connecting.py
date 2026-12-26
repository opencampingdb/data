"""The schemas and generated types a release carries for Connecting apps.

Usage:
    python -m pipeline.connecting --out dist            # the schema files
    python -m pipeline.connecting --out dist --types    # also the Swift and Kotlin types

Every release attaches the schema files (SCHEMA_FILES and CONNECTING_SCHEMA_FILE),
and the organisation's GitHub Pages site serves the ones of the latest release
at the URL each schema's $id names (SCHEMA_BASE_URL).

schema/place.schema.json is strict: it refuses any key it does not list, which
catches typos in places/. A Connecting app must instead read records with
fields it does not know, since a new optional field or fact is a minor format
change. connecting_schema() makes the Connecting-app place schema from the
strict one, so the two never drift:

- every object allows unknown properties. An object whose keys are all matched
  by one pattern (fact_sources, fact_dates, fact_rules) gives unknown keys the
  same value schema as known ones.
- a value that may gain new ones in a minor change is any string: kind, each
  fact_rules value (a new kind may bring a rule named after it), each
  fact_sources value (a new source came with formats 13.3 and 13.6) and the fact
  vehicle_access. The known values stay listed in x-ocdb-known-kinds,
  x-ocdb-known-rules, x-ocdb-known-sources and x-ocdb-known-values. A closed
  list would make the generated types refuse a whole record over one new value.

The Swift (Codable) and Kotlin (kotlinx.serialization) types in TYPE_FILES are
generated from the Connecting-app schema by tools/types/generate.mjs, which runs
the version of quicktype-core pinned in tools/types/package-lock.json. Install
it with `npm ci --ignore-scripts` in tools/types.
"""

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .common import write_text

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"
TYPES_DIR = Path(__file__).resolve().parent.parent / "tools" / "types"
TYPES_SCRIPT = TYPES_DIR / "generate.mjs"
# The node binary to run. Tests point it at a missing one.
NODE_ENV = "TYPES_NODE"

# Where the organisation's GitHub Pages site serves the schemas. Each schema's
# $id is this followed by its file name.
SCHEMA_BASE_URL = "https://opencampingdb.github.io/schema/"
STRICT_PLACE_SCHEMA = "place.schema.json"
CONNECTING_SCHEMA_FILE = "place.connecting.schema.json"
# The schema files in schema/ that a release attaches and the site serves.
SCHEMA_FILES = tuple(sorted(path.name for path in SCHEMA_DIR.glob("*.schema.json")))
SWIFT_FILE = "OpenCampingDBPlace.swift"
KOTLIN_FILE = "OpenCampingDBPlace.kt"
TYPE_FILES = (SWIFT_FILE, KOTLIN_FILE)


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def open_objects(node):
    """A copy of a schema node in which every object allows unknown properties."""
    if isinstance(node, list):
        return [open_objects(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {key: open_objects(value) for key, value in node.items()}
    if out.get("additionalProperties") is False:
        patterns = out.get("patternProperties", {})
        if len(patterns) == 1 and not out.get("properties"):
            # Unknown keys get the value schema the known ones have.
            out["additionalProperties"] = copy.deepcopy(next(iter(patterns.values())))
        else:
            del out["additionalProperties"]
    return out


def connecting_schema(strict: dict | None = None) -> dict:
    """The Connecting-app place schema, made from the strict one."""
    strict = strict if strict is not None else load_schema(STRICT_PLACE_SCHEMA)
    schema = open_objects(strict)
    schema["$id"] = SCHEMA_BASE_URL + CONNECTING_SCHEMA_FILE
    schema["title"] = "Open Camping DB place record, for Connecting apps"
    schema["description"] = (
        "One line of places.ndjson.gz in a release. Made from " + strict["$id"]
        + " by pipeline.connecting: every object here also allows properties it does not list, "
        "and kind, each fact_sources value and vehicle_access are any string, so a record from a "
        "later minor format version still validates. Ignore fields and kinds your app does not know, "
        "treat a source it does not know as not from OSM, and a vehicle_access value it does not know "
        "as a restriction you can't explain."
    )
    kind = schema["properties"]["kind"]
    schema["properties"]["kind"] = {
        "description": kind["description"] + " New kinds may be added in a minor format version: "
        "show an unknown kind under its group.",
        "type": "string",
        "minLength": 1,
        "x-ocdb-known-kinds": kind["enum"],
    }
    # A rule for a new kind is named kind:<that kind>, so a rule name is any string too.
    open_map_values(schema["properties"]["fact_rules"], "x-ocdb-known-rules")
    open_map_values(schema["properties"]["fact_sources"], "x-ocdb-known-sources")
    vehicle_access = schema["properties"]["facts"]["properties"]["vehicle_access"]
    vehicle_access.update({"type": "string", "minLength": 1, "x-ocdb-known-values": vehicle_access.pop("enum")})
    return schema


def open_map_values(node: dict, known: str) -> None:
    """Makes each value of a map keyed by fact any string, with the known values listed under `known`."""
    node["additionalProperties"] = {"type": "string", "minLength": 1, known: node["additionalProperties"]["enum"]}
    for pattern in node.get("patternProperties", {}).values():
        pattern.clear()
        pattern.update(node["additionalProperties"])


def write_schemas(out_dir: Path) -> list[str]:
    """Copy the schema files into out_dir and write the Connecting-app place schema. Returns the file names."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in SCHEMA_FILES:
        shutil.copyfile(SCHEMA_DIR / name, out_dir / name)
    write_text(
        out_dir / CONNECTING_SCHEMA_FILE,
        json.dumps(connecting_schema(), indent=2, ensure_ascii=False) + "\n",
    )
    return [*SCHEMA_FILES, CONNECTING_SCHEMA_FILE]


def generator_ready() -> bool:
    """True when node and the pinned quicktype-core are both there."""
    node = shutil.which(os.environ.get(NODE_ENV, "node"))
    return bool(node) and (TYPES_DIR / "node_modules" / "quicktype-core").is_dir()


def write_types(out_dir: Path) -> list[str]:
    """Generate TYPE_FILES in out_dir from the CONNECTING_SCHEMA_FILE there. Returns the file names.

    The generator writes to temporary files, which are renamed to TYPE_FILES
    only when it succeeds and both are non-empty. On any failure every type
    file is removed, including any from an earlier run, so a partial or stale
    file is never attached to a release.
    """
    out_dir = Path(out_dir)
    final = [out_dir / name for name in TYPE_FILES]
    temporary = [out_dir / f".{name}.tmp" for name in TYPE_FILES]
    try:
        if not generator_ready():
            raise RuntimeError(
                "node or quicktype-core is not installed: run npm ci --ignore-scripts in tools/types"
            )
        node = shutil.which(os.environ.get(NODE_ENV, "node"))
        for path in temporary:
            path.unlink(missing_ok=True)
        run = subprocess.run(
            [node, str(TYPES_SCRIPT), str(out_dir / CONNECTING_SCHEMA_FILE), *map(str, temporary)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"tools/types failed: {run.stderr.strip()[:2000]}")
        for name, path in zip(TYPE_FILES, temporary):
            if not path.is_file() or not path.stat().st_size:
                raise RuntimeError(f"tools/types wrote no {name}")
        for source, target in zip(temporary, final):
            os.replace(source, target)
    except BaseException:
        for path in (*temporary, *final):
            path.unlink(missing_ok=True)
        raise
    return list(TYPE_FILES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--types", action="store_true", help="also generate the Swift and Kotlin types (needs node)")
    args = parser.parse_args(argv)
    written = write_schemas(args.out)
    if args.types:
        written += write_types(args.out)
    for name in written:
        print(args.out / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
