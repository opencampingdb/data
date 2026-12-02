# Connecting an app

Any app may use Open Camping DB and send feedback to it. In short:

1. Fetch the manifest from the stable URL, and stop if its `format_version`
   is higher than the one your app reads (section 1).
2. Download each file from its `url` and check its `bytes` and `sha256`
   (section 2).
3. Compare `data_version` to stay current, and redirect merged ids, or keep
   the SQLite database current with changesets (section 3).
4. Read the records, treating every missing fact as not known (section 4).
5. Show `© OpenStreetMap contributors, Open Camping DB` wherever the data
   appears (section 5).
6. Send what travellers report through the feedback intake (section 6).

## 1. Download

Fetch the manifest from the stable URL. GitHub answers with a redirect, so
follow redirects.

```
GET https://github.com/opencampingdb/data/releases/latest/download/manifest.json
```

```json
{
  "format_version": 13,
  "format_minor": 5,
  "layout_version": 3,
  "data_version": "20261030T160000Z-abc1234",
  "release": "data-20261030T160000Z",
  "generated": "2026-10-30T16:00:00Z",
  "places": {
    "file": "places.ndjson.gz",
    "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/places.ndjson.gz",
    "sha256": "...", "bytes": 6176559, "count": 96538
  },
  "reviews": {
    "file": "reviews.ndjson.gz",
    "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/reviews.ndjson.gz",
    "sha256": "...", "bytes": 407, "count": 2
  },
  "merged": {
    "file": "merged.ndjson.gz",
    "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/merged.ndjson.gz",
    "sha256": "...", "bytes": 7863, "count": 350
  },
  "commons": {
    "file": "commons.ndjson.gz",
    "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/commons.ndjson.gz",
    "sha256": "...", "bytes": 310948, "count": 1497
  },
  "database": {
    "file": "ocdb.sqlite.gz",
    "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/ocdb.sqlite.gz",
    "sha256": "...", "bytes": 14337061, "unpacked_bytes": 93212672
  },
  "changesets": [
    {
      "file": "changeset-20261030T090000Z-0a1b2c3.bin.gz",
      "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/changeset-20261030T090000Z-0a1b2c3.bin.gz",
      "sha256": "...", "bytes": 10948, "unpacked_bytes": 61820,
      "from": "20261030T090000Z-0a1b2c3", "to": "20261030T160000Z-abc1234", "day": false
    },
    {
      "file": "changeset-day-2026-10-29.bin.gz",
      "url": "https://github.com/opencampingdb/data/releases/download/data-20261030T160000Z/changeset-day-2026-10-29.bin.gz",
      "sha256": "...", "bytes": 104957, "unpacked_bytes": 702316,
      "from": "20261029T231500Z-9f8e7d6", "to": "20261030T160000Z-abc1234", "day": true
    }
  ],
  "licence": "ODbL-1.0",
  "attribution": "© OpenStreetMap contributors, Open Camping DB"
}
```

### Format versions

If `format_version` is higher than the one your app understands, keep the
data you have and stop: the record format has changed in a way your app
cannot read. Read any release whose `format_version` is the one your app
knows or lower, whatever its `format_minor`.

`format_version` rises only when a reader of the previous format would
misread the records: a field removed or renamed, a field whose meaning
changes, or a new value in an existing field (such as `fee` gaining
`"donation"` in format 7). Each rise is announced in an issue labelled
[`format-change`](https://github.com/opencampingdb/data/issues?q=label%3Aformat-change)
on this repository at least 7 days before the first release that carries it,
so apps can ship a reader first. Watch the repository's issues to hear about
it.

`format_minor` rises for a change a reader of the same `format_version` can
read without updating: a new optional field or fact, a new file in the
manifest, records left out of a release, or a new kind (see section 4). It
goes back to 0 when `format_version` rises. To stay readable through these
changes, ignore fields, facts and manifest entries your app does not know.
The schemas in [schema/](schema/) reject unknown fields, which is right for
checking this repository but wrong for reading a release.

`layout_version` is the version of the SQLite tables (section 3), and rises
separately.

What each format changed, newest first:

- **13.5**: the manifest's `database` and `changesets` entries carry
  `unpacked_bytes`, the file's size once gunzipped, and a changeset at least
  as large unpacked as the database is no longer listed (section 3). An app
  on its `from` release finds no path and downloads the whole database.
- **13.4**: `fact_dates` also dates each value from OSM (each `fact_sources`
  entry that is `osm`) with the place's `osm.timestamp`, when it has one
  (section 4). An app that took any `fact_dates` entry to mean a value not
  from OSM should read the source from `fact_sources`.
- **13.3** (`layout_version` 3): the source `overture` in `fact_sources`, a
  gap fill from Overture Maps (section 4), and Overture candidates: places
  with `osm: null`, `overture` as the source of their name and location, and
  `standing`. An app that expects only the sources of format 13.2 should
  treat an unknown source as not from OSM.
- **13.2**: the facts `protected_area`, `nearest_waterway` and
  `nearest_feature` (section 4), and `label`, a description of a place to
  stay that has no name (section 4). A place with no OSM `name` tag takes
  its name from `official_name`, `loc_name` or `alt_name` when it has one.
- **13.1** (`layout_version` 3): the facts `locality`, the nearest town, and
  `lga`, the council area a place is in (section 4), and the `localities`
  table of `ocdb.sqlite.gz` (section 3).
- **13.0** (`layout_version` 2): `fees.ndjson.gz` and the `fees` table of
  `ocdb.sqlite.gz` are gone, because what travellers paid is no longer
  collected. New facts `charge`, `charge_conditional` and `charge_powered`
  hold the price a place publishes, and `osm.check_dates` says when a mapper
  last checked a charge in OSM.
- **12.5**: the fact `nearest_major_road`. `motorbikes` is filled from OSM
  (`motorcycle`, then `motor_vehicle`), where it means motorbikes may enter.
  `seasonal_closure` is retired: its values stay, and no new ones are taken.
- **12.4**: the facts `fuels`, `air`, `hot_water`, `toilet_type`, `operator`
  and `nearest_boat_ramp`. `bins`, `booking_required`, `fishing`, `phone_2`
  and `booking_url` are filled from OSM, `dump_station` is set on a place to
  stay whose dump station is for guests only, and `pub`, `fuel` and
  `car_wash` are set from OSM objects inside a place.
- **12.3**: the facts `nearest_beach`, `sharks` and `marine_stingers`.
- **12.2**: `ocdb.sqlite.gz`, the `changesets` and `layout_version` (section
  3).
- **12.1**: the kind `reserve_campsite`.
- **12.0**: the source `rule` in `fact_sources`, with `fact_rules` naming the
  rule (section 4). An app that expects only the sources of format 11 must
  handle it. Also the facts `pets_months` and `vehicle_access`.
- **11.1**: `commons.ndjson.gz`, Wikimedia Commons photos matched to places
  to stay.
- **11.0**: the source `community_report` in `fact_sources`.
- **10.0**: `standing` on places travellers added. Places that are `held` or
  `hidden` are left out.
- **9**: `photos.ndjson.gz` is gone. Open Camping DB holds no photos.
- **8**: `photos.ndjson.gz`.
- **7**: `fee` may be `"donation"`, `caravans` may be `"offroad"` and `pets`
  may be `"seasonal"`. 51 facts for site features and contacts, seven kinds
  (`backpacker_hostel`, `roofed_accommodation`, `long_vehicle_parking`,
  `food_and_drink`, `recreation_area`, `heritage` and `experience`), and a
  `kind` entry in `fact_sources`.
- **6**: `fees.ndjson.gz`, what travellers paid (removed in 13).
- **5**: every review carries `contributor` and may carry `visited_nearby`,
  and hidden reviews are left out.
- **4**: `last_confirmed`.
- **3**: `osm.timestamp` and `fact_dates`.
- **2**: the kinds of section 4 and `group`, replacing the eight kinds of
  format 1 (`camp_site`, `caravan_site`, `rest_area`, `dump_station`,
  `drinking_water`, `toilets`, `shower`, `picnic_site`). Every place kept its
  `id`.

`format_minor` was introduced in format 10. Formats 3, 4, 6, 9 and 10 would
each have been a `format_minor` rise under today's rule.

### Fetch the files

Fetch each file from its `url` field. Each data file's `url` points at the
file in the release the manifest belongs to (a changeset's points at the
release that made it, section 3), and a release's files never change, so
the files always match the manifest even if a newer release is published
while you download. Do not build file URLs yourself from the stable
`latest/download/` address.

## 2. Check the files

Before using a file, check that its length equals `bytes` and that the
SHA-256 of the downloaded (still compressed) bytes, as lowercase hex, equals
`sha256`. If either differs, throw the download away, keep the data you
already have and try again later. Because the files come from the `url`
fields, a mismatch means a damaged download, not a newer release, so a
mismatch that repeats should be reported in an issue on this repository.

Then decompress with gzip and read one JSON object per line, as UTF-8.

```sh
curl -fsSL -o manifest.json https://github.com/opencampingdb/data/releases/latest/download/manifest.json
python3 - <<'PY'
import hashlib, json, urllib.request
entry = json.load(open("manifest.json"))["places"]
data = urllib.request.urlopen(entry["url"]).read()
assert len(data) == entry["bytes"] and hashlib.sha256(data).hexdigest() == entry["sha256"], "damaged download"
open(entry["file"], "wb").write(data)
print("places.ndjson.gz checks out:", entry["count"], "places")
PY
```

## 3. Stay current

Store the `data_version` of the data you have. To update, fetch the manifest
and compare its `data_version` with yours. If they are equal, you are current
and need nothing else. If they differ, download and check the files as above
and swap them in only once both checks pass, so a failed update never leaves
you with half a dataset.

Treat `data_version` as an opaque string and compare it only for equality.
Checking once a day is plenty: the OSM sync runs once a night, and a release
follows each change to `main`, which can be several times an hour. Do not
poll more often than once an hour. Only the newest 60 releases are kept, so
do not store file URLs for later: always start again from the manifest.

### Redirect merged places

Sometimes one place is recorded twice, and the two records are merged into
one, by a person or by a documented rule (the same name and group, under
50 m apart and no major road between) whose merges a person reviews. The
record that is dropped leaves `places.ndjson.gz`, and its id is listed in `merged.ndjson.gz` (the `merged` entry in the manifest), one line
per merged id:

```json
{"id":"ocdb_01M66H48SBTFGJFH6HPDK5WAF8","merged_into":"ocdb_01M66H48SBTFGJFH6HPDK5WAF7"}
```

If your app stored an id (a favourite, a note, a trip) that no longer appears
in `places.ndjson.gz`, look it up in `merged.ndjson.gz` and move what you
stored to `merged_into`. A redirect always takes one step: `merged_into` is
never itself merged. The kept place also carries the merged place's reviews
and rating. An id found in neither file has been removed, which only a
person does, for example on a takedown request.

### The SQLite database

Each release also comes as an SQLite database, `ocdb.sqlite.gz` (the
`database` entry in the manifest), so an app can query the release directly
instead of importing the NDJSON files. It holds the same release as those
files, plus each place's state, a table of towns and two search tables. Check its `bytes` and `sha256` as in section
2, then decompress it with gzip to get an SQLite 3 database file (page size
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
| `attribution` | TEXT | as in the manifest, to show as section 5 says |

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

### Changesets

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
[pipeline/README.md](pipeline/README.md#database-and-changesets). An app on
that release finds no path and downloads the whole database (step 3 below).

No changeset is listed that is at least as large unpacked as the release's
database: applying it would need more memory than taking the whole database.

The list starts again, empty, when there is no earlier database to start
from: the first release with a database, and the first release after a
`layout_version` rise.

To update the database you have:

1. Read your `data_version` from the `release` table, and fetch the newest
   manifest (section 1). If the data versions are equal, stop.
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

## 4. Use the records

The schemas in [schema/](schema/) are the contract. Some points to keep in mind:

- `id` is stable. Use it to link your own data (favourites, notes) to a place.
  It is never reused.
- Every fact is optional. A missing fact means "not known", not "no".
- `status` is `open`, `reported_closed` (at least one user said it has
  closed, not yet confirmed), `temporarily_closed` (set by the owner, often
  with a `reopens` date, YYYY-MM-DD) or `closed`. Show `reported_closed` as
  a warning rather than hiding the place. (`merged` exists only in the
  repository, on tombstones, and never appears in `places.ndjson.gz`.)
- `rating` is `null` until a place has accepted reviews. It counts only the
  reviews in `reviews.ndjson.gz`.
- Each line of `reviews.ndjson.gz` has a stable `id` (`rev_<ulid>`), the
  `place`, `stars`, `text`, `visited` (YYYY-MM), `created`, the `app` that
  sent it and `contributor`, an opaque id (`ctr_` and 16 hex characters) of
  the account or attested install that wrote it. It is never a name or email,
  and it is the same on every review from one contributor through one app, so
  your app can let a traveller hide everything from one contributor on their
  own phone. `visited_nearby: true` means the app saw the phone near the
  place in the 60 days before the review. One contributor has at most one
  review per place: a newer one replaces the older. Reviews hidden after
  reports and reviews from blocked contributors are left out of the release.
  Let travellers report a review (see section 6).
- Each line of `commons.ndjson.gz` links one place to stay (group
  `overnight`) with up to 5 photos on Wikimedia Commons, best first:
  `{"place", "files"}`. Open Camping DB holds no photos: the files stay on
  Commons, each under its own licence. Each file has `file` (its Commons name,
  without `File:`), `width` and `height` of the original, `thumb` (a 960 px
  wide standard thumbnail) and `full` (1920 px, or the original when it is
  smaller), `page` (the file's Commons page), `licence` (for example
  `CC BY-SA 4.0` or `CC0`), `licence_url` when the licence has one (always a
  page on `creativecommons.org`, or Flickr's page for files with no known
  copyright restrictions), `credit` (the author, plain text with no angle
  brackets; absent only for public domain and CC0 files),
  `match` and `distance_m` (from the place). `match` says how sure the match
  is, from the file's title: `name` (the place's name with a camping word, or
  its whole name, within 2 km), `camping` (a camping word within 250 m, only
  for a place with no distinctive name, such as "Campsite 10") or `area` (the
  place's name without a camping word, within 500 m: often a view of the
  surroundings rather than the place). Show `area` photos as the
  surroundings, or not at all. Photos of plants and animals and historic
  photos are left out. A photo travellers reported as not of the place is
  listed in `moderation/commons-do-not-match.json` and never matched to it
  again. Only licences that allow any use with credit
  are kept (CC0, public domain, CC BY and CC BY-SA). Photos are matched again
  every 30 days, so a file deleted from Commons drops out. Show the credit
  beside each photo (section 5) and load only `thumb` and `full`, which
  Wikimedia's robot policy asks for. Set a descriptive `User-Agent` on the
  requests, as the Wikimedia User-Agent policy asks.
- `osm` is `null` for places that did not come from OpenStreetMap: places
  contributed directly to Open Camping DB, new places from feedback, places
  found only in community reports, Overture candidates and farm stays their
  owners listed.
- `standing` is only on a place a traveller added in an app, or an Overture
  candidate. `shown` means
  nobody has checked it yet: show it with a "not checked yet" label and let
  travellers leave such places out. `confirmed` means two travellers near it
  have found it there. The release leaves out new places that are `held` for
  a person or `hidden` after reports, and a place its adder withdrew is
  deleted. A place without `standing` is from OpenStreetMap, contributed,
  from community reports or checked by a person. New places reach a release
  some time after they are added. To show them sooner, read the recent
  places list (section 6).
- `moderator` is only on a place a traveller added: a person's `restore` or
  `hide`, with the time, which wins over the reports and checks before it.
  Apps need not read it: `standing` already reflects it.
- `fact_sources` says where each fact came from: `osm`, `feedback` (from apps),
  `contributed` (given directly to Open Camping DB under the ODbL), `owner`
  (the place's verified owner), `community_report` (anonymous community
  reports from public camping groups, imported by a person; see below),
  `overture` (a gap fill from Overture Maps; see below) or
  `rule` (set by a documented rule, not reported by anyone; see below). It may
  also have `name`, `location`, `kind`, `status` and `description` entries.
  When `name`, `location` or `kind` is missing, the name, position and kind
  come from OSM. A place with `osm: null` and `contributed` name and location
  is a contributed place, and one with `community_report` name and location
  was found only in community reports. A `status` entry says who closed or
  reopened the place.
- `community_report` values come from what travellers wrote in public
  camping groups, without their names. Only facts are kept. They are second
  hand and may be old, so show their date: in `fact_dates` it is the first
  day of the month the report was made (a report from "around March 2026"
  is `2026-03-01T00:00:00Z`), not when it was imported. A place
  found only in community reports is located at a specific mapped feature,
  never a town centre. These values are never passed to OpenStreetMap.
- `overture` values come from Overture Maps places matched to the place:
  a name for a place with none, and the website, phone and address where
  the place has no value. They only fill gaps: a value from OSM, a
  traveller, a contributor, the owner or a community report replaces one,
  and travellers' reports can take one down. Their `fact_dates` entry is
  the day they were taken. A place with `osm: null` and `overture` name and
  location is an Overture candidate, a place Overture lists and OSM lacks,
  published with `standing` `shown`. These values are never passed to
  OpenStreetMap.
- `rule` values are what a place of that kind usually has, set by the
  release where no source gives a value. `fact_rules` names the rule for
  each one, and [schema/fact_rules.json](schema/fact_rules.json) lists them:
  `kind:public_toilet`, `kind:drinking_water_point`, `kind:public_shower` and
  `kind:dump_point` set the place's own feature (`toilets`,
  `drinking_water`, `showers` and `dump_station`, all `true`), and
  `national_park` sets `pets: "no"` on a `national_park_campsite`, since
  most Australian national parks allow no dogs. A `reserve_campsite` has no
  such rule: regional parks, game reserves and river reserves often allow
  dogs. Any value from OSM, a
  traveller, a contributor or the owner wins over a rule, `false` included,
  so a single park that allows dogs says so. Present a rule fact as
  "usually": for example "Usually no dogs (national park)", never as a firm
  fact. A rule value has no `fact_dates` entry, and is never passed to
  OpenStreetMap. A report that confirms or corrects it is welcome (section 6).
- How fresh a place's information is: `osm.timestamp` is when its OSM object
  was last edited by anyone, in UTC. `fact_dates` gives, for each value that
  did not come from OSM (each `fact_sources` entry that is `feedback`,
  `contributed`, `owner`, `community_report` or `overture`), when it was accepted, or for
  `community_report` when it was reported. For each value from OSM it holds
  `osm.timestamp`, the last edit of the object, which is the newest that
  value can be: OSM does not say when each tag was set. A place without
  `osm.timestamp` has no date for its OSM values. A rule value has none. The
  newest of these is when someone last said something about the place. `updated` is when the
  record's content last changed in Open Camping DB, which is not the same:
  it moves when OSM data is refreshed, whatever its age. Older records may
  lack `osm.timestamp` until the next OSM sync. Prices change, so show when
  a charge was checked: `fact_dates` for a value from feedback, the owner or
  a contributor, and for a value from OSM `osm.check_dates.charge` (or
  `.charge_conditional`), from the object's `check_date:charge` tag, when
  OSM has one, else its `fact_dates` entry (`osm.timestamp`).
- `last_confirmed` is when a traveller last checked the place in an app and
  found it there, in UTC. It is the time the check was accepted, usually
  within the hour after it was sent. One traveller's check is enough to set it, and it
  is only set while the place is open: if `status` changed later, the date
  in `fact_dates.status` is newer. It does not move `updated`, so it can be
  later than `updated`. Places nobody has checked have no `last_confirmed`.
  Show it as "Confirmed by a traveller" with its date, apart from the
  freshness of the information, because it says the place exists, not that
  its facts are right.
- Site features are true or false facts: who can get in (`wheelchair`,
  `motorhomes`, `camper_trailers`, `motorbikes`, `big_rigs`, `generators`),
  what is there (`non_drinking_water`, `laundry`, `kitchen`, `bbq`,
  `drive_through`, `ensuite_sites`, `bins`, `picnic_tables`, `campfires`,
  `cabins`, `pub`), what to do (`swimming`, `fishing`, `walking_tracks`,
  `scenery`, `wildlife`, `playground`, `games_room`, `shade`,
  `cycling_tracks`, `offroad_tracks`, `boat_ramp_nearby`, `near_road`),
  services (`telstra_signal`, `mobile_signal`, `wifi`, `tv_reception`,
  `pet_sitting`, `fuel`, `lpg`, `car_wash`, `vehicle_storage`) and warnings
  (`self_contained_only`, `crocodiles`, `sharks`, `marine_stingers`,
  `seasonal_closure` (retired), `dangerous_when_wet`, `over_50s`, `nudist`).
- Other facts hold a value. [schema/place.schema.json](schema/place.schema.json)
  describes each one:

  | Fact | Value |
  |---|---|
  | `brand` | the park chain or club, such as `big4` |
  | `operator` | who runs the place (a council, a parks agency, a company) |
  | `fuels` | the fuels sold (below) |
  | `air` | air for tyres |
  | `hot_water` | hot water in the showers or basins |
  | `toilet_type` | `flush`, `pit`, `chemical` or `dry` |
  | `charge` | what a standard site costs as the place publishes it, in OSM's `charge` syntax, `<amount> <currency>[/<unit>][/<time unit>]`, such as `57 AUD/night` |
  | `charge_conditional` | the exceptions to `charge`, in OSM's `charge:conditional` syntax, such as `75 AUD/night @ (Dec-Jan)` |
  | `charge_powered` | what a powered site costs, in the syntax of `charge` (an extension: OSM has no tag for it) |
  | `address` | the street address: an object with `unit`, `housenumber`, `street` or a rural `place`, `suburb`, `state` and `postcode`, each there only when known |
  | `email`, `phone_2` | contacts |
  | `facebook`, `instagram`, `tiktok`, `x` | https links |

- Charges from OSM are kept as OSM has them, so some are out of the `charge`
  syntax (`$12`). The feedback SDK's `parseCharge` reads a value and returns
  null for one it can't read: show that one as written.
- `vehicle_access` says who may use a place when only some vehicles may:
  `heavy_vehicles_only` means only heavy vehicles (trucks) may stop there,
  and others can be fined. Show it plainly on the place, and consider
  leaving such places out for travellers in cars, vans and caravans. It
  comes from OSM tags (`hgv=designated` with `motorcar=no` or
  `motor_vehicle=no`, or `access=no` with `hgv=yes` or `designated`), or
  from a fact report. More
  values may be added later, so treat an unknown value as a restriction you
  can't explain rather than ignoring it.
- `dump_station: true` on a place to stay can be a dump station for its
  guests only (OSM `sanitary_dump_station=customers`). A dump point or any
  other place whose dump station is for customers only has no
  `dump_station` from OSM, since it is not open to everyone.
- `fuels` lists the fuels a place sells, in this order: `diesel`,
  `unleaded_91`, `e10`, `unleaded_95`, `unleaded_98`, `e85`, `adblue` and
  `lpg`. Its `lpg` is LPG at the pump (OSM `fuel:lpg`). The `lpg` fact is
  different: it says gas bottles are refilled or swapped there, and comes
  only from travellers and owners. `big_rigs` also comes only from
  travellers and owners: it means a rig 10 m or longer can get in and turn
  around, which OSM's `hgv` access tag does not say.
- `motorbikes` says whether motorbikes may enter: a permission, not whether
  the way in suits one. It comes from OSM `motorcycle` (`yes`, `designated`
  or `permissive` is `true`, `no` is `false`), or from `motor_vehicle` the
  same way when `motorcycle` is absent, so a walk-in site with
  `motor_vehicle=no` has `false`.
- `seasonal_closure` is retired: the open months in `opening_hours` replace
  it. Values already in the data stay valid and can still be read, but no
  new ones are taken. Read `opening_hours` for when a place is open.
- `nearest_beach` is the nearest OSM beach (`natural=beach`) within 5 km of
  the place: `distance_m`, from the place's location to the nearest point of
  the beach, 0 inside it and rounded to 10 m, and the beach's `name` when it
  has one. It is worked out from OSM at each sync, so its source is always
  `osm` and fact reports cannot set it. A place with no beach within 5 km
  has none. Swimming holes and swimming areas in rivers, creeks and lakes are
  places of their own (kind `swimming_spot`): find the ones near a place by
  their location.
- `nearest_boat_ramp` is the nearest OSM boat ramp (`leisure=slipway`)
  within 5 km of the place, read and rounded the same way as
  `nearest_beach`: `distance_m` to the nearest point of the ramp, and the
  ramp's `name` when it has one. A boat ramp is a place too (kind
  `boat_ramp`), and its own `nearest_boat_ramp` is the next ramp, never
  itself. Its source is always `osm` and fact reports cannot set it. The
  traveller fact `boat_ramp_nearby` is separate and unchanged.
- `nearest_major_road` is the nearest major OSM road within 500 m of the
  place: a `highway=motorway`, `trunk`, `primary` or `secondary` road, their
  `_link` roads, or a one-way `tertiary` road (one carriageway of a divided
  road). `distance_m` is to the nearest point of the road's line, rounded to
  10 m, and `name` is the road's name, or its `ref` (such as `A1`) when it
  has no name. A place with no major road within 500 m has none. Its source
  is always `osm` and fact reports cannot set it. The traveller fact
  `near_road`, that road noise carries, is separate and unchanged: a road
  can be close and quiet, or further away and still heard.
- `locality` is the nearest OSM town to the place: a node tagged
  `place=city`, `place=town` or `place=village` with a name, within 50 km,
  as `{"name": "Winton", "osm_id": 247811870, "type": "town", "distance_m":
  4120}`. `distance_m` is the straight-line distance to the town's node,
  rounded to 10 m, and `osm_id` matches the `localities` table (section 3).
  Hamlets and suburbs do not count. A place with no town within 50 km has
  none. Its source is always `osm` and fact reports cannot set it.
- `lga` is the council area the place lies in: the OSM
  `boundary=administrative`, `admin_level=6` relation around it (a council,
  shire, city or municipality, or an unincorporated area), as `{"name":
  "Winton Shire", "osm_id": 11676713}`. A place outside all of them, such as
  one offshore, has none. Its source is always `osm` and fact reports cannot
  set it.
- `protected_area`, `nearest_waterway` and `nearest_feature` say what a
  place lies in or beside, from named OSM objects, on places of every
  group. Each name is as tagged in OSM.
  `protected_area` is the smallest named area the place lies in tagged
  `boundary=protected_area`, `boundary=national_park` or
  `leisure=nature_reserve`, or `landuse=forest` with "State Forest" in its
  name, as `{"name": "Oxley Wild Rivers National Park", "osm_id": 1234567,
  "osm_type": "relation"}`. `nearest_waterway` is the nearest named
  `waterway=river`, `stream`, `creek`, `canal` or `brook` within 200 m, as
  `{"name": "Black Bobs Creek", "osm_id": 23456789, "distance_m": 90}`,
  with the distance to the nearest point of the line, rounded to 10 m.
  `nearest_feature` is the nearest named `natural=water`, `beach`, `bay`,
  `peak`, `waterfall`, `spring`, `gorge`, `cave_entrance`, `cape` or
  `wetland` within 300 m, as a node or an area (0 m inside it), or, when
  there is none, the nearest named `place=locality` or `place=hamlet` node
  within 1 km, as `{"name": "Mount Gibraltar", "type": "peak", "osm_id":
  345678, "osm_type": "node", "distance_m": 220}`, where `type` is the
  `natural` or `place` value. Their source is always `osm` and fact reports
  cannot set them.
- `label` is only on a place to stay with no name of its own: a description
  built by the release from the three facts above, such as
  `{"text": "Campground by Black Bobs Creek", "from": "nearest_waterway"}`.
  The text is the kind's label, then "by" a waterway (or "on the" a river),
  else "at" a beach, "by" water, a bay, spring, waterfall or wetland, or
  "near" any other feature, a locality or hamlet included, else "in" the
  protected area. Two places in one state with the same text each add their
  `locality`, as in "Campsite on the Murray River, Corowa". Places that
  still share a text say where they are instead: the distance to 100 m and
  the point of the eight-point compass from their `locality`, or from the
  nearest town when they have none, as in "Reserve campsite on the Murray
  River, 1.8 km NE of Merbein". Places within about 100 m of each other,
  such as the cabins of one lodge, can still share a text. `from` names the
  fact the text came from. It is a description, not a name: show it in
  place of a name if you like, but never as the place's name, never in a
  report as a name, and never send it to OpenStreetMap. A place with none
  of the three facts has no `label`; describe it some other way, or by its
  kind alone.
- `pub`, `fuel` and `car_wash` are also `true` from OSM when an
  `amenity=pub`, `amenity=fuel` or `amenity=car_wash` lies inside the
  place's area, such as a pub inside a caravan park. A place mapped as a
  single point has no area, so it gets these only from fact reports. OSM
  never sets them to `false`.
- `crocodiles`, `sharks` and `marine_stingers` warn about dangerous animals
  in the water nearby. `marine_stingers` covers box jellyfish, Irukandji and
  other dangerous jellyfish, which come in season in tropical waters.
  `crocodiles` also comes from OSM when the place itself, or an OSM object
  within 1 km, carries `hazard=crocodile` (or `crocodiles`) or
  `hazard:animal=crocodile`. OSM has no tag in use for sharks or jellyfish,
  so those two come only from fact reports. A missing warning does not mean
  the water is safe: show these as what someone reported, never their
  absence as an all clear.
- `pets_months` goes only with `pets: "seasonal"`: the months dogs are
  allowed, as one OpenStreetMap month range of two different months, such
  as `May-Sep` or `Dec-Feb` (a range may wrap the year end). A single month
  or a list of ranges is not used. It is OSM's
  `dog:conditional=yes @ (May-Sep)`. A seasonal place without it allows dogs
  in some months that nobody has given yet. A fact report may set it, with a
  value in the same form, or clear it.
- `access` is the vehicle needed on the road in (`2wd`, `awd`, `4wd`).
  `entry` is who may stay (`public`, `customers`, `permit`, `private`).
  Consider leaving `private` places out of what you show.
- Records gone from OpenStreetMap are kept until a person reviews them, so a
  place may linger for a while after it has really closed. When a mapper draws
  a place again as another object, its record keeps its id and follows it.

### Owners and private property

A place's owner can claim it through the owner page at
`https://opencampingdb.github.io/owners/`. Once a person has approved the
claim, the place has `owner_verified: true`, and the owner can update its
facts, phone, website, `booking_url`, a short `description` and a temporary
closure directly. Those values have the source `owner` in `fact_sources`.
An app can offer a "Do you run this place?" button that opens the owner page
with the place's id.

- `description` is plain text from the owner, at most 500 characters,
  moderated like reviews. Show it as the owner's words.
- `booking_url` (always https) and `booking_required` say how and whether to
  book. Either can also come from OSM (`booking_url` from `website:booking`,
  then `reservation:website`), with the source `osm`. An owner's value
  always wins: sync never replaces a value whose source is `owner`.
- `farm_stay` is a station or farm stay: an OSM camp or caravan site whose
  name says so, or private land its owner has listed. Open Camping DB never
  adds private land that OSM does not map unless its owner lists it. A farm
  stay an owner listed always has `osm: null`, `entry: "private"`,
  `booking_required: true`, and a `booking_url` or a `phone`. Show every
  farm stay as private property and tell people to book first, in these
  words or close to them: "Private property. Book with the owner first." Do
  not show a farm stay as a free camp or a public
  place, and do not offer directions without the booking link or phone next
  to them.
- Any place with `entry: "private"` is private property. Label it the same
  way.

### Kinds and groups

`kind` says what a place is and `group` says which family it belongs to:
`overnight`, `utility`, `services`, `attraction`, `emergency` or `transport`.
Filter on `group` to show, for example, only places to stay. The kinds are
the 22 site types of the OTWD (Open Touring and Waypoint Database)
vocabulary, plus 11 Open Camping DB extensions.
[schema/kinds.json](schema/kinds.json) holds the same list in
machine-readable form, with each kind's `origin` (`otwd` or `ocdb`), and new
kinds may be added in later
versions, so show an unknown kind under its group rather than dropping it.

| `kind` | Label | `group` |
|---|---|---|
| `free_camp` | Free camp | overnight |
| `paid_campground` | Paid campground | overnight |
| `caravan_park` | Caravan park | overnight |
| `national_park_campsite` | National park campsite | overnight |
| `state_forest_campsite` | State forest campsite | overnight |
| `reserve_campsite` | Reserve campsite (protected area, not a national park) | overnight |
| `showground` | Showground | overnight |
| `campground` | Campground (fee not known) | overnight |
| `farm_stay` | Farm stay (private, book first) | overnight |
| `backpacker_hostel` | Backpacker hostel | overnight |
| `roofed_accommodation` | Roofed accommodation (cabins, motels) | overnight |
| `rest_area` | Rest area | utility |
| `dump_point` | Dump point | utility |
| `drinking_water_point` | Drinking water point | utility |
| `public_toilet` | Public toilet | utility |
| `public_shower` | Public shower | utility |
| `laundromat` | Laundromat | utility |
| `picnic_site` | Picnic area | utility |
| `long_vehicle_parking` | Long vehicle parking | utility |
| `information_centre` | Information centre | services |
| `fuel` | Fuel | services |
| `lpg_refill_swap` | LPG refill or swap | services |
| `mechanic` | Mechanic | services |
| `food_and_drink` | Food and drink | services |
| `attraction` | Attraction | attraction |
| `lookout` | Lookout | attraction |
| `swimming_spot` | Swimming spot | attraction |
| `boat_ramp` | Boat ramp | attraction |
| `recreation_area` | Recreation area (day use) | attraction |
| `heritage` | Arts, history and culture | attraction |
| `experience` | Experience (tours, tastings) | attraction |
| `hospital_emergency` | Hospital (emergency) | emergency |
| `ferry_terminal` | Ferry terminal | transport |

How each kind is derived from OpenStreetMap is described in
[pipeline/README.md](pipeline/README.md). A `drinking_water_point` may carry
the fact `water_type`: `tank_fill` for a tap suited to filling tanks, or
`fountain` for a drinking fountain, which often is not.

### Mapped facts and extensions

Every fact in [schema/place.schema.json](schema/place.schema.json) except
`near_road` carries `x-ocdb-class`, so your app can label it honestly:

- `mapped`: the dataset can fill it from OpenStreetMap. `x-osm` names the
  tag, or the OSM objects a nearby fact comes from (`nearest_beach` from
  `natural=beach`, `pub` from an `amenity=pub` inside the place's area). A
  mapped fact can still come from a traveller for one place: `fact_sources`
  says where each value came from.
- `proposable`: an extension a mapper could check at the place. OSM has no tag for it yet, so the value only comes from reports.
  `x-osm` is the form a tag could take, a suggestion for whoever proposes
  one, not a tag in use.
- `ocdb_only`: an opinion or a personal account, which OSM can never hold.
- `retired`: no new values are taken, and values already in the data stay
  valid and readable. `x-osm` names where the information now lives, and
  the fact also carries JSON Schema's `"deprecated": true`.
  `seasonal_closure` is retired in favour of the open months in
  `opening_hours`.

A value of a mapped fact that OSM has no value for is listed under
`x-ocdb-extension-values` on that fact, with its own class. JSON Schema
validators ignore all three keys.

Proposable extensions, with the OSM form each could take:

| Fact | OSM form |
|---|---|
| `generators` | `generators=yes/no` |
| `camper_trailers` | `camper_trailer=yes/no` |
| `big_rigs` | `big_rigs=yes/no` |
| `non_drinking_water` | `non_drinking_water=yes/no` |
| `drive_through` | `drive_through_sites=yes/no` |
| `ensuite_sites` | `ensuite=yes/no` |
| `swimming` | `swimming=yes/no` |
| `walking_tracks` | `walking_tracks=yes/no` |
| `games_room` | `games_room=yes/no` |
| `shade` | `shade=yes/no` |
| `cycling_tracks` | `cycling_tracks=yes/no` |
| `offroad_tracks` | `4wd_tracks=yes/no` |
| `boat_ramp_nearby` | `boat_ramp_nearby=yes/no` |
| `telstra_signal` | `mobile_signal:telstra=yes/no` |
| `mobile_signal` | `mobile_signal=yes/no` |
| `tv_reception` | `tv_reception=yes/no` |
| `pet_sitting` | `pet_sitting=yes/no` |
| `lpg` | `lpg_bottles=yes/no` |
| `vehicle_storage` | `vehicle_storage=yes/no` |
| `self_contained_only` | `self_contained_vehicles=only` |
| `sharks` | `hazard=shark` on a warning sign or beach, read within 1 km |
| `marine_stingers` | `hazard=jellyfish` on a warning sign or beach, read within 1 km |
| `dangerous_when_wet` | `dangerous_when_wet=yes/no` |
| `charge_powered` | `charge:powered_site=*`, in the syntax of `charge` |
| `caravans: "offroad"` (a value) | `caravans=offroad` |

Open Camping DB only: `scenery`, `wildlife`, `rating` and reviews, and the
`access` value `unknown`. `near_road`, a traveller's report that road noise
carries, has no class yet.

`pets: "seasonal"` is the dataset's own value, but it is mapped: it is read
from and written as `dog:conditional=yes @ (<pets_months>)`.

No tag is proposed to OpenStreetMap by the pipeline. A person picks an
extension, checks that no tag in use covers it, and decides whether to
document or propose it.

## 5. Show the attribution

Every screen that shows this data, including a map, a list or a place page,
must show:

```
© OpenStreetMap contributors, Open Camping DB
```

It must be visible without the user going looking for it, for example in the
map corner or at the foot of a place page, and it should link to
`https://www.openstreetmap.org/copyright` and
`https://github.com/opencampingdb/data`.

The data is under the ODbL 1.0 with contents under the DbCL 1.0 (see
[LICENSE](LICENSE), [LICENSE-CONTENTS](LICENSE-CONTENTS) and
[NOTICE](NOTICE)). If you publicly use or share a database adapted from this
one, for example merged with your own places, that database must also be
offered under the ODbL.

A Commons photo from `commons.ndjson.gz` carries its own credit as well:
show `credit` and `licence` beside or on the photo, link `licence_url` and
`page`, and say if you changed the photo beyond resizing it, for example
`Photo: Jane Doe, CC BY-SA 4.0, via Wikimedia Commons`. A CC BY-SA photo you
crop or edit stays under CC BY-SA. Don't use Wikimedia's logos or suggest
that Wikimedia endorses your app.

## 6. Send feedback

Apps send what their users report to the Open Camping DB intake. The
[feedback-engine](https://github.com/opencampingdb/feedback-engine)
repository holds the intake and a client SDK for JavaScript, TypeScript,
React Native and the web (`@opencampingdb/feedback`, version 0.31.0). Its
[integration guide](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md) is the full reference: what each submission
holds, how the client queues and retries, App Attest and Play Integrity, and
the release updater. For an app key, the intake host, or help connecting your
app, open an issue with the **App key** form in
[feedback-engine](https://github.com/opencampingdb/feedback-engine/issues/new/choose).

### Install the SDK

The SDK is not published to npm. Build it from the feedback-engine
repository and install the package file it makes, as in
[section 2 of the integration guide](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md#2-install):

```sh
git clone https://github.com/opencampingdb/feedback-engine.git
cd feedback-engine
npm ci
npm run build -w packages/sdk
npm pack -w packages/sdk   # writes opencampingdb-feedback-<version>.tgz
```

Then, in your app:

```sh
npm install /path/to/opencampingdb-feedback-<version>.tgz
```

Keep the `.tgz` where every build can reach it, so every build installs the
same version.

### The intake

Without the SDK, send each submission as JSON:

```
POST https://<intake host>/v1/feedback
X-App-Key: <your app key>
Content-Type: application/json
```

```json
{
  "type": "report",
  "place": "ocdb_01M66CKP2X55A8CVGR95ZFJ170",
  "device": "6f1c2c1e-6c4b-4f0e-9a39-2a1f5d6c2b7e",
  "app_version": "1.0.0",
  "consent": true,
  "report": {"kind": "fact", "fact": "power", "value": true, "first_hand": "seen_nearby"}
}
```

- `type` is one of `report`, `review`, `check`, `review_report` and
  `withdraw`, or a photo or erasure type that the integration guide
  describes. Owners' claims, listings and updates have types of their own,
  in the feedback-engine's
  [owners guide](https://github.com/opencampingdb/feedback-engine/blob/main/docs/owners.md).
- `place` is the record `id`, or `null` for a new place, in which case
  `location` (`{"lat": ..., "lon": ...}`) is required and `report.kind` is
  `new_place`.
- `report.kind` is `closed`, `reopened`, `fact`, `doubt`, `contact`,
  `wrong_location`, `new_place`, `name`, `description`, `kind`, `remove`,
  `commons_mismatch` or `other`. A `fact` report carries `fact` and `value`.
  A charge is a `fact` report of `charge`, `charge_conditional` or
  `charge_powered` in OSM's `charge` syntax. A `doubt` says a fact is wrong
  without giving a value, and a `contact` report says a contact is `wrong`
  or `spam`. A `commons_mismatch` report says a Commons photo is not of the
  place.
- A report of what a person at the place sees (`fact`, `doubt`, `name`,
  `closed`, `reopened`, `kind` or `wrong_location`) may carry `first_hand`:
  `seen_nearby` when the app saw the phone near the place in the last
  month, or `says_so` when the traveller says they were there in the last
  month. Never send the location itself. Only first-hand values reach OSM's
  mappers (see [maproulette/README.md](maproulette/README.md)).
- `review` is `{"stars": 1-5, "text": "...", "visited": "YYYY-MM"}`, with
  `"visited_nearby": true` when the app saw the phone near the place in the
  last 60 days. Review text is published, so it must not hold names, email
  addresses, phone numbers, links or advertising.
- `review_report` is `{"review": "rev_<ulid>", "reason": "..."}` with
  `reason` `spam_ad`, `offensive`, `off_topic`, `fake` or
  `personal_details`.
- `check` is `{"visited": "YYYY-MM-DD", "still_there": true}`, with
  `"nearby": true` when the app saw the phone near the place.
- `device` is a random UUID your app creates once per install. Never send a
  hardware ID, advertising ID, account ID, name or email. The intake hashes
  it before storing it.
- `contributor` is an opaque id for the traveller's account (a keyed hash,
  never a name or email), 16 to 128 letters, digits, `_` and `-`. Reviews
  and review reports need it, unless the app key proves the install with
  App Attest or Play Integrity instead.
- `consent` must be `true`, and only after the user has agreed that their
  contribution is licensed under the ODbL 1.0 and DbCL 1.0. The SDK exports
  the wording as `CONSENT_TEXT`. Ask once, in plain words, before the first
  submission.

Responses:

| Status | Meaning |
|---|---|
| `202 {"id": "fb_<ulid>"}` | received |
| `400` | the body does not match the schema, or `consent` is not `true` |
| `401` | missing or unknown app key, or a missing or failed attestation the key requires |
| `403` | the app key may not send this type, or the app version is older than the key allows |
| `410 {"error": "fee_retired"}` | a `fee` submission: what travellers paid is no longer collected |
| `429` | a daily limit reached (per device, network, contributor and app key). Try again later |

The integration guide lists every answer and its error codes.

A new place's id is `ocdb_` and the `fb_<ulid>` the intake answers with,
without its `fb_`. A `withdraw` with that id as `place`, from the same
install, takes the place back within 24 hours.

### Recent places and changes

New places and changes that went live are served before they reach a
release, within about 30 seconds of their report:

```
GET https://<intake host>/v1/places/recent?bbox=<west>,<south>,<east>,<north>
```

It needs no app key, and `bbox` is optional. Lay `places` and `changes` over
your release, joined by `id`. The SDK's `withRecentChanges` does it for
changes, and the integration guide says how long each entry stays and how
to read its `standing`.

### What happens to feedback

The apply run decides feedback every hour, and accepted changes reach apps
with the next release. The rules (how many devices must agree, which reports
go to a person, when a review is published, how closures and new places are
decided) are in the feedback-engine README under
[How the quality rules work](https://github.com/opencampingdb/feedback-engine#how-the-quality-rules-work).

Corrections to names, positions and OSM tags are best made in OpenStreetMap
itself, where every map benefits. The nightly sync picks them up.
