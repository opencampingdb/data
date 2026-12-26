# The SQLite database and changesets

The tables of `ocdb.sqlite.gz`, how to query them and how to keep a copy
current with changesets. The [quickstart](../../CONNECTING.md) shows a first
query.

## The SQLite database

Each release also comes as an SQLite database, `ocdb.sqlite.gz` (the
`database` entry in the manifest), so an app can query the release directly
instead of importing the NDJSON files. It holds the same release as those
files, plus each place's state and a table of towns. Check its `bytes` and `sha256` as in
[check the files](format-and-updates.md#check-the-files), then decompress it with gzip to get an SQLite 3 database file (page size
4096, rollback journal):

```sh
gunzip -k ocdb.sqlite.gz
sqlite3 ocdb.sqlite "SELECT data_version, format_version, layout_version FROM release"
sqlite3 ocdb.sqlite "SELECT id, name, kind FROM places WHERE state = 'TAS' AND \"group\" = 'overnight' LIMIT 5"
```

Every table has a declared primary key, and each holds what one NDJSON file
holds. A `record` column holds the line exactly as it is in the NDJSON file,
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
`localities (lga)`. [Places in a map area](#places-in-a-map-area) shows
the query that uses `places_lat_lon`, and [search on the
device](#search-on-the-device) builds a full-text index in a table of the
app's own.

`layout_version` (in the manifest, in the `release` table and as `PRAGMA
user_version`) is the version of these tables, columns and indexes. It
rises whenever any of them changes. Layout 1 came with format 12.2, and
layout 2 (format 13) dropped the `fees` table, and layout 3 (format 13.1)
added the `localities` table. If the manifest's
`layout_version` is one your app cannot read, keep the database you have.

Treat the release tables as read only: a changeset (below) expects them to
be exactly as the release left them. Keep your app's own data, such as places
a traveller added or edits laid over released places, in tables of your own
or in an attached database, and read both together through a view. Add no
triggers to the release tables.

## Places in a map area

Filter on a box of latitude and longitude. SQLite answers it from the
`places_lat_lon` index:

```sql
SELECT id, name, kind, lat, lon FROM places
WHERE lat BETWEEN :south AND :north AND lon BETWEEN :west AND :east
```

`EXPLAIN QUERY PLAN` shows `SEARCH places USING INDEX places_lat_lon (lat>?
AND lat<?)`: the index narrows the rows by latitude and SQLite checks the
longitude on each of them. On a desktop it returns the places of a town-sized
box in well under a millisecond. The box from latitude -39 to -34 and
longitude 141 to 151, over Victoria and southern New South Wales, holds
28,404 places in the release `data-20261203T022548Z` and takes about 27 ms.
A phone is slower.

For places within a distance of a point, take the box that holds the circle,
then work out the true distance of each row in your app (the haversine
formula in the [quickstart](../../CONNECTING.md) does) and drop the rows
beyond it. With the distance `d` in kilometres, the box is the point's
latitude plus and minus `d / 111.32`, and its longitude plus and minus
`d / (111.32 * cos(latitude))`.

A box that crosses longitude 180 has a west edge larger than its east edge.
Ask for both sides of the line, which still uses the index:

```sql
SELECT id, name, kind, lat, lon FROM places
WHERE lat BETWEEN :south AND :north AND (lon >= :west OR lon <= :east)
```

Every place in the data is in Australia and its external territories,
between longitudes 96 and 168 east, so a box across 180 finds only the ones
on its west side. Keep longitudes between -180 and 180 when you work out a
box.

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

The [SDKs](../../CONNECTING.md#sdks) do all of this for you when they read the
data. A JavaScript app that keeps the database with an SQLite library of its
own can use `createReleaseUpdater` from `@opencampingdb/ocdb-js/feedback`:
it finds the path, checks every file, applies the chain in one transaction
through four calls you write over that library, falls back to the whole
database, and says why when an update fails. See
[Keeping the data current](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md#10-keeping-the-data-current)
in the integration guide.

## Search on the device

The database has no full-text index. An app that searches places by words
builds its own with SQLite's FTS5, from the `places` table, in a table of its
own: never one in the released tables, so changesets still apply. Put it in a
database of the app's own attached to the release (as here), or in the
release file under a name no release uses.

The index covers each place's `name`, the `text` of its `label`, its town
(`facts.locality.name`) and its `description`. It is contentless (`content =
''`): it holds the words and each place's `rowid`, not a copy of the text,
and a search joins back to `places`. Rebuild it whole:

```sql
ATTACH 'search.sqlite' AS own;
BEGIN;
DROP TABLE IF EXISTS own.place_search;
CREATE VIRTUAL TABLE own.place_search USING fts5(
  name, label, town, description,
  content = '', tokenize = 'unicode61 remove_diacritics 2'
);
INSERT INTO own.place_search (rowid, name, label, town, description)
  SELECT rowid, name,
         json_extract(record, '$.label.text'),
         json_extract(record, '$.facts.locality.name'),
         json_extract(record, '$.description')
  FROM places;
COMMIT;
```

Run it after downloading a whole database, and after each update by
changesets, before the next search. A `rowid` of `places` is only stable
until the next update (a changeset gives a new row a new `rowid`), so a
search on an index older than the table can join to the wrong place.
`remove_diacritics 2` lets "cafe" find "Café".

Search it, with a name match ranked above a town or description match:

```sql
SELECT p.id, coalesce(p.name, json_extract(p.record, '$.label.text'), p.kind) AS title
FROM own.place_search s JOIN places p ON p.rowid = s.rowid
WHERE place_search MATCH :words
ORDER BY bm25(place_search, 10.0, 5.0, 1.0, 1.0)
LIMIT 20
```

`:words` uses FTS5's query syntax: `broome` finds every place with that
word in any of the four columns, `broo*` matches the start of a word,
`town:broome` looks only at the town and `"cable beach"` matches the phrase.
Quote what a traveller types, or strip FTS5's operators from it, before
passing it as `:words`.

On a desktop, the rebuild for the release of 3 December 2026 (96,951 places)
takes about 0.2 seconds and the index file is about 2.7 MB. A search takes
well under a millisecond. A phone is slower: run the rebuild off the screen's
thread, after the update finishes.

FTS5 is in most SQLite builds, including Python's. expo-sqlite includes it on
iOS and Android unless the app sets the `enableFTS` option of its config
plugin to `false`. Its web build has no full-text search.
