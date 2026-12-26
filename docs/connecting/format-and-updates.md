# Format versions and updates

How to download a release, check it, keep it current and follow merged
places. Start with the [quickstart](../../CONNECTING.md) if you have not
read it.

## The manifest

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
  "attribution": "© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia"
}
```

## Format versions

If `format_version` is higher than the one your app understands, keep the
data you have and stop: the record format has changed in a way your app
cannot read. Read any release whose `format_version` is the one your app
knows or lower, whatever its `format_minor`.

`format_version` rises only when a reader of the previous format would
misread the records: a field removed or renamed, a field whose meaning
changes, or a new value in an existing field (such as `fee` gaining
`"donation"` in format 7), other than the ones listed under `format_minor` below. Each rise is announced in an issue labelled
[`format-change`](https://github.com/opencampingdb/data/issues?q=label%3Aformat-change)
on this repository at least 7 days before the first release that carries it,
so apps can ship a reader first. Watch the repository's issues to hear about
it.

`format_minor` rises for a change a reader of the same `format_version` can
read without updating: a new optional field or fact, a new file in the
manifest, records left out of a release, a new kind (see [kinds and groups](owners-and-kinds.md#kinds-and-groups)), a new
`fact_sources` value (treat one you do not know as not from OSM) or a new
`vehicle_access` value (treat one you do not know as a restriction you can't
explain). It goes back to 0 when `format_version` rises. To stay readable through these
changes, ignore fields, facts and manifest entries your app does not know.
The schemas in [schema/](../../schema/) reject unknown fields, which is right for
checking this repository but wrong for reading a release. To check a release,
use the Connecting-app place schema,
[place.connecting.schema.json](https://opencampingdb.github.io/schema/place.connecting.schema.json),
made from the strict one: it allows unknown fields at every level and any
`kind`, `fact_sources`, `fact_rules` or `vehicle_access` value. Each schema is served at the URL its `$id` names, and every release
attaches the schemas. Releases also attach Swift (Codable) and Kotlin
(kotlinx.serialization) place types generated from the Connecting-app schema,
except on a night the generator could not run.

`layout_version` is the version of the SQLite tables (see [the SQLite database](sqlite-and-changesets.md)), and rises
separately.

What each format changed, newest first:

- **13.8**: a place to stay whose name says it can't be stayed at (closed,
  former, no camping, a festival office, a camp for an event's workers) is
  released with `status` `closed`, the source `rule` for `status` in
  `fact_sources`, and the rule's name under `fact_rules.status` (see
  [facts](facts.md)). A reader of 13.7 sees an ordinary closed place.
- **13.7**: the fact `entrances`, where a place that is an OSM area is
  entered from the road (see [facts](facts.md)). A new optional fact, so a
  reader of 13.6 is unaffected.
- **13.6**: every place's `address` is completed from G-NAF and Geoscape's
  suburb boundaries (see [facts](facts.md)). The source `gnaf` in `fact_sources`
  marks an address taken wholly from G-NAF, and an address may now hold only
  `suburb`, `state` and `postcode`, with no `street` or `place`, for a place
  with no street address of its own. An app that expects only the sources of
  format 13.5, or a street or place in every address, should treat `gnaf` as
  an official source and show the address parts it has. Raised as a minor
  change by decision, as 13.3 was
  ([#349](https://github.com/opencampingdb/data/issues/349)).
- **13.5**: the manifest's `database` and `changesets` entries carry
  `unpacked_bytes`, the file's size once gunzipped, and a changeset at least
  as large unpacked as the database is no longer listed (see [changesets](sqlite-and-changesets.md#changesets)). An app
  on its `from` release finds no path and downloads the whole database.
- **13.4**: `fact_dates` also dates each value from OSM (each `fact_sources`
  entry that is `osm`) with the place's `osm.timestamp`, when it has one
  (see [facts](facts.md)). An app that took any `fact_dates` entry to mean a value not
  from OSM should read the source from `fact_sources`.
- **13.3** (`layout_version` 3): the source `overture` in `fact_sources`, a
  gap fill from Overture Maps (see [facts](facts.md)), and Overture candidates: places
  with `osm: null`, `overture` as the source of their name and location, and
  `standing`. An app that expects only the sources of format 13.2 should
  treat an unknown source as not from OSM.
- **13.2**: the facts `protected_area`, `nearest_waterway` and
  `nearest_feature` (see [facts](facts.md)), and `label`, a description of a place to
  stay that has no name (see [facts](facts.md)). A place with no OSM `name` tag takes
  its name from `official_name`, `loc_name` or `alt_name` when it has one.
- **13.1** (`layout_version` 3): the facts `locality`, the nearest town, and
  `lga`, the council area a place is in (see [facts](facts.md)), and the `localities`
  table of `ocdb.sqlite.gz` (see [the SQLite database](sqlite-and-changesets.md)).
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
- **12.2**: `ocdb.sqlite.gz`, the `changesets` and `layout_version` (see
  [the SQLite database](sqlite-and-changesets.md)).
- **12.1**: the kind `reserve_campsite`.
- **12.0**: the source `rule` in `fact_sources`, with `fact_rules` naming the
  rule (see [facts](facts.md)). An app that expects only the sources of format 11 must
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
- **2**: the [kinds](owners-and-kinds.md#kinds-and-groups) and `group`, replacing the eight kinds of
  format 1 (`camp_site`, `caravan_site`, `rest_area`, `dump_station`,
  `drinking_water`, `toilets`, `shower`, `picnic_site`). Every place kept its
  `id`.

`format_minor` was introduced in format 10. Formats 3, 4, 6, 9 and 10 would
each have been a `format_minor` rise under today's rule.

## Fetch the files

Fetch each file from its `url` field. Each data file's `url` points at the
file in the release the manifest belongs to (a changeset's points at the release that made it, see
[changesets](sqlite-and-changesets.md#changesets)), and a release's files never change, so
the files always match the manifest even if a newer release is published
while you download. Do not build file URLs yourself from the stable
`latest/download/` address.

## Check the files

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

## Stay current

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

## Cache and ship a copy

Releases are published on GitHub only. There is no mirror, so when GitHub
cannot be reached an app cannot download a release. Plan for that:

- Keep the last release that passed its checks on the device or server, with
  its `data_version`, and use it until a newer one has downloaded and passed
  its checks.
- Ship a copy of a recent release inside the app, so the first launch works
  with no network. On the first update the app compares that copy's
  `data_version` with the manifest's as usual.
- Treat a failed manifest fetch like an unchanged `data_version`: keep what
  you have and try again later.

An outage then delays updates and never empties the app. Because every app
starts from the manifest, a mirror could be added later without breaking
apps that follow these steps. An app that ships a copy of a release also
ships the licence texts with it (see [attribution](attribution.md#licences-in-the-app)).

## Redirect merged places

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
