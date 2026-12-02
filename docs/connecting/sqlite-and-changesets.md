# The SQLite database and changesets

The tables of `ocdb.sqlite.gz`, how to query them and how to keep a copy
current with changesets. The [quickstart](../../CONNECTING.md) shows a first
query.

## The SQLite database

Each release also comes as an SQLite database, `ocdb.sqlite.gz` (the
`database` entry in the manifest), so an app can query the release directly
instead of importing the NDJSON files. It holds the same release as those
files, plus each place's state, a table of towns and two search tables. Check its `bytes` and `sha256` as in
[check the files](format-and-updates.md#check-the-files), then decompress it with gzip to get an SQLite 3 database file (page size
4096, rollback journal):

```sh
gunzip -k ocdb.sqlite.gz
sqlite3 ocdb.sqlite "SELECT data_version, format_version, layout_version FROM release"
sqlite3 ocdb.sqlite "SELECT id, name, kind FROM places WHERE state = 'TAS' AND \"group\" = 'overnight' LIMIT 5"
```

Every ordinary table has a declared primary key. Each of the first six
holds what one NDJSON file holds; the search tables (below) are made from
`places`. A `record` column holds the line exactly as it is in the NDJSON file,
so a field without a column of its own is still there to read.

`release`, one row:

| Column | Type | Value |
|---|---|---|
| `id` | INTEGER, primary key | always 1 |
| `data_version` | TEXT | as in the manifest |
| `release` | TEXT | the release tag, as in the manifest |
| `generated` | TEXT | as in the manifest |
| `format_version` | INTEGER | as in the manifest |
| `format_minor` | INTEGER | as in the manifest |
| `layout_version` | INTEGER | the version of these tables (below) |
| `licence` | TEXT | as in the manifest |
| `attribution` | TEXT | as in the manifest, to show as [attribution](attribution.md) says |

`places`, one row per line of `places.ndjson.gz`:

| Column | Type | Value |
|---|---|---|
| `id` | TEXT, primary key | `id` |
| `name` | TEXT | `name`, or NULL |
| `kind` | TEXT | `kind` |
| `group` | TEXT | `group` (quote the name in SQL: `"group"`) |
| `lat` | REAL | `location.lat` |
| `lon` | REAL | `location.lon` |
| `status` | TEXT | `status` |
| `state` | TEXT | the Australian state or territory the place is in, or NULL (below) |
| `standing` | TEXT | `standing`, or NULL |
| `rating_count` | INTEGER | `rating.count`, or NULL when `rating` is null |
| `rating_mean` | REAL | `rating.mean`, or NULL when `rating` is null |
| `updated` | TEXT | `updated` |
| `record` | TEXT | the whole record as JSON |

`state` is the state or territory the place is in, from OpenStreetMap's
`boundary=administrative`, `admin_level=4` outlines in Australia, or NULL
for a place outside all of them. The code is the outline's `ref` tag in OSM:

| Code | State or territory |
|---|---|
| `NSW` | New South Wales (with Lord Howe Island) |
| `VIC` | Victoria |
| `QLD` | Queensland |
| `SA` | South Australia |
| `WA` | Western Australia |
| `TAS` | Tasmania |
| `NT` | Northern Territory |
| `ACT` | Australian Capital Territory |
| `JBT` | Jervis Bay Territory |
| `CX` | Christmas Island |
| `CC` | Cocos (Keeling) Islands |
| `HIMI` | Heard Island and McDonald Islands |
| `NF` | Norfolk Island (no `ref` in OSM: its `ISO3166-1` tag) |
| `CR` | Coral Sea Islands (no `ref` or ISO code in OSM: its FIPS 10-4 code) |
| `AT` | Ashmore and Cartier Islands (no `ref` or ISO code in OSM: its FIPS 10-4 code) |

OSM's outlines take in the coastal waters, so places on beaches, jetties and
near-shore islands have their state. A place out on a reef, such as a
pontoon on the outer Great Barrier Reef, is outside every outline and has
NULL.

`merged`, one row per line of `merged.ndjson.gz`: `id` (TEXT, primary key)
and `merged_into` (TEXT).

`reviews`, one row per line of `reviews.ndjson.gz`: `id` (TEXT, primary key),
`place` (TEXT), `stars` (INTEGER), `visited` (TEXT), `created` (TEXT) and
`record` (TEXT, the whole review as JSON).

`commons`, one row per line of `commons.ndjson.gz`: `place` (TEXT, primary
key) and `files` (TEXT, the `files` array as JSON).

`localities`, one row per OpenStreetMap node tagged `place=city`,
`place=town` or `place=village` with a name, in Australia:

| Column | Type | Value |
|---|---|---|
| `osm_id` | INTEGER, primary key | the OSM node id, as in a place's `locality.osm_id` |
| `name` | TEXT | the node's `name` |
| `type` | TEXT | `city`, `town` or `village` |
| `state` | TEXT | the state or territory the town is in, or NULL, worked out as for `places` |
| `lga` | TEXT | the name of the council area the town is in (as a place's `lga.name`), or NULL |
| `lat` | REAL | the node's latitude |
| `lon` | REAL | the node's longitude |
| `population` | INTEGER | the node's `population` tag when it is a whole number, or NULL |

The table comes from the OSM data of the nightly sync behind the release.
To list the places near a town, match `json_extract(record,
'$.facts.locality.osm_id')` on `places` to its `osm_id`, or search by `lat`
and `lon`:

```sh
sqlite3 ocdb.sqlite "SELECT osm_id, name, lga FROM localities WHERE state = 'QLD' AND type = 'town' ORDER BY name LIMIT 5"
sqlite3 ocdb.sqlite "SELECT id, name FROM places WHERE json_extract(record, '$.facts.locality.osm_id') = 247811870"
```

The indexes are `places_kind` on `places (kind)`, `places_group` on
`places ("group")`, `places_state` on `places (state)`, `places_lat_lon` on
`places (lat, lon)`, `reviews_place` on `reviews (place)`,
`localities_state` on `localities (state)` and `localities_lga` on
`localities (lga)`.

`places_cells` (layout 4) is a spatial index on ordinary columns, for the
places in a map area. Every place is in one cell of a grid of 0.1 degree
squares, and the table's primary key is `(cell, place)`:

| Column | Type | Value |
|---|---|---|
| `cell` | INTEGER | `CAST((lat + 90) * 10 AS INTEGER) * 3600 + CAST((lon + 180) * 10 AS INTEGER)` |
| `place` | TEXT | the place's `id` |

So each row of the grid, 0.1 degrees of latitude, is one run of cell
numbers. For a bounding box, take each grid row from the south edge to the
north edge, read that row's cells from the west edge to the east edge on
the key, and keep the places inside the box itself:

```sql
WITH RECURSIVE box(south, west, north, east) AS (SELECT -37.3, 142.3, -37.0, 142.7),
rows(row) AS (
    SELECT CAST((south + 90) * 10 AS INTEGER) FROM box
    UNION ALL
    SELECT row + 1 FROM rows, box WHERE row < CAST((north + 90) * 10 AS INTEGER)
)
SELECT p.id, p.name, p.lat, p.lon FROM rows, box
JOIN places_cells c ON c.cell BETWEEN row * 3600 + CAST((west + 180) * 10 AS INTEGER)
                                  AND row * 3600 + CAST((east + 180) * 10 AS INTEGER)
JOIN places p ON p.id = c.place
WHERE p.lat BETWEEN south AND north AND p.lon BETWEEN west AND east;
```

Work the cells out with this SQL, as written, so they match the table. A
box that crosses longitude 180 is two boxes.

`places_search` (layout 4) is an FTS5 full-text search table, one row per
place, tokenised with `unicode61 remove_diacritics 2`, so case and accents
are ignored (`cafe` finds `café`):

| Column | Value |
|---|---|
| `id` | the place's `id` (not searched) |
| `name` | `name`, or NULL |
| `label` | `label.text`, or NULL |
| `town` | `facts.locality.name`, the nearest town, or NULL |
| `description` | `description`, or NULL |

```sql
-- Places matching every word, best match first.
SELECT p.id, p.name, s.label, s.town FROM places_search s JOIN places p ON p.id = s.id
WHERE places_search MATCH 'bush camp' ORDER BY rank LIMIT 20;
-- As someone types: a prefix, in the name and label only.
SELECT id, name, label FROM places_search WHERE places_search MATCH '{name label}: cree*' ORDER BY rank;
```

Join on `id`, not on rowid: the FTS5 rowid is not the `places` rowid.
Quote what a person types as an FTS5 string (`"..."`, with `"` doubled), or
words such as `AND` and characters such as `-` are read as query syntax.

FTS5 keeps its index in five ordinary tables, `places_search_data`,
`places_search_idx`, `places_search_content`, `places_search_docsize` and
`places_search_config`, and changesets carry them row by row like every
other table (below). Read them only through `places_search`.

What layout 4 needs from SQLite: nothing new to read the other tables or to
apply changesets, and FTS5 (`SQLITE_ENABLE_FTS5`, in most builds) only to
query `places_search`. Without FTS5, a query of `places_search` fails with
"no such module: fts5", and nothing else changes: the five tables above are
plain tables to that SQLite, changesets apply to them as to any other, and
`places_cells` works. There are no triggers and no R*Tree. The tokeniser
option `remove_diacritics 2` needs SQLite 3.27 or later.

Apply changesets on a connection of their own, opened for the apply and
closed after it. FTS5 keeps what it read of its index in each connection,
and a connection does not see its own writes to FTS5's tables, so a
connection that searched `places_search` before applying a changeset can
go on giving the old answers. Other connections see the change. Apply with
defensive mode off (`SQLITE_DBCONFIG_DEFENSIVE`, off by default): it makes
FTS5's tables read only, so the apply fails and leaves the database as it
was.

`layout_version` (in the manifest, in the `release` table and as `PRAGMA
user_version`) is the version of these tables, columns and indexes. It
rises whenever any of them changes. Layout 1 came with format 12.2, and
layout 2 (format 13) dropped the `fees` table, layout 3 (format 13.1)
added the `localities` table, and layout 4 added the search tables
`places_cells` and `places_search`, changing no other table. If the manifest's
`layout_version` is one your app cannot read, keep the database you have.

Treat the release tables as read only: a changeset (below) expects them to
be exactly as the release left them. Keep your app's own data, such as places
a traveller added or edits laid over released places, in tables of your own
or in an attached database, and read both together through a view. Add no
triggers to the release tables.

## Changesets

The `changesets` entry in the manifest lists every changeset into each of
the newest 50 releases, ordered by `from`, so the newest manifest alone gives
the path from any of those releases to the newest one. Each entry has:

- `from` and `to`, the `data_version` of the release it starts from and of
  the release it gives.
- `file`, `url`, `sha256` and `bytes`. The `url` points at the release that
  made the changeset (the one tagged for `to`), so it stays valid for as long
  as that release is kept.
- `unpacked_bytes`, the changeset's size once gunzipped. The `database` entry
  has one too. Use them to choose between a path and the whole database
  before downloading anything, for example on a phone whose SQLite library
  needs the whole changeset in memory to apply it.
- `day`, `true` for a daily changeset (below).

Each file is a gzipped changeset in SQLite's standard session extension
format, which `sqlite3changeset_apply` applies in any SQLite built with the
session extension (`SQLITE_ENABLE_SESSION` and
`SQLITE_ENABLE_PREUPDATE_HOOK`). Applied to the database of its `from`
release, a changeset gives exactly the rows of its `to` release in every
table. The release build applies each one and compares every table before
publishing it.

Each release makes at most two changesets into itself:

- `changeset-<data_version>.bin.gz`, from the release just before.
- `changeset-day-<YYYY-MM-DD>.bin.gz`, with `day: true`, from the last
  release of the previous UTC day (the date in the name is that day), when
  that is not the release just before. A phone that was current yesterday
  catches up with one file.

Neither is made from a release whose database holds a review that has since
left, unless its contributor replaced it with a newer review, because a
changeset holds the old values of a row it deletes. The full rule is in
[pipeline/README.md](../../pipeline/README.md#database-and-changesets). An app on
that release finds no path and downloads the whole database (step 3 below).

No changeset is listed that is at least as large unpacked as the release's
database: applying it would need more memory than taking the whole database.

The list starts again, empty, when there is no earlier database to start
from: the first release with a database, and the first release after a
`layout_version` rise.

To update the database you have:

1. Read your `data_version` from the `release` table, and fetch the newest
   manifest (see [the manifest](format-and-updates.md#the-manifest)). If the data versions are equal, stop.
2. If the manifest's `layout_version` is not the one your database has,
   download the whole database, if your app can read that layout.
3. Find a path in `changesets` from your `data_version` to the manifest's:
   start from the entries whose `from` is yours and follow `to` into `from`.
   Prefer the path with the fewest files, which uses the daily changesets.
   If there is none, because your release is older than the list, download
   the whole database. Download the whole database too when the path's
   `unpacked_bytes` add up to at least the database's, or when one changeset
   on it is larger unpacked than your app can apply.
4. Download each changeset on the path, check its `bytes` and `sha256`, and
   apply them in order with `sqlite3changeset_apply`, aborting on any
   conflict, in one transaction.

A database updated by changesets holds the same rows as the newest
`ocdb.sqlite.gz`, but not the same bytes, so check it by its `data_version`,
not by a file hash. If a download, a check or the apply fails, keep the
database you had (the transaction leaves it unchanged) and try again later.

In JavaScript, TypeScript or React Native, the feedback SDK's
`createReleaseUpdater` does these steps for you: it finds the path, checks
every file, applies the chain in one transaction through four calls you write
over your SQLite library, falls back to the whole database, and says why when
an update fails. See
[Keeping the data current](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md#10-keeping-the-data-current)
in the integration guide.
