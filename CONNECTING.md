# Connecting an app: quickstart

A Connecting app is an app that reads Open Camping DB releases and may send
feedback to it. Any app may be one. This page takes you from nothing to a
list of places near a point. The [reference pages](#where-to-go-next) hold
the details.

**Start from the release manifest. Do not clone this repository.** It holds
about 98,000 files and the pipeline that builds them, which an app never
needs. Every release is a handful of files listed in one small manifest.

## SDKs

Use an SDK if there is one for your app. Each one reads places and sends
feedback:

| Your app | SDK | Read places | Send feedback |
| --- | --- | --- | --- |
| JavaScript, TypeScript, React Native, web | [ocdb-js](https://github.com/opencampingdb/ocdb-js#readme) | [`@opencampingdb/ocdb-js/places`](https://github.com/opencampingdb/ocdb-js/blob/main/docs/places.md) | [`@opencampingdb/ocdb-js/feedback`](https://github.com/opencampingdb/ocdb-js/blob/main/docs/feedback.md) |
| Swift: iPhone, iPad, Mac | [ocdb-swift](https://github.com/opencampingdb/ocdb-swift#readme) (beta) | [`OpenCampingDBPlaces`](https://github.com/opencampingdb/ocdb-swift#quickstart) | [`OpenCampingDBFeedback`](https://github.com/opencampingdb/ocdb-swift#send-feedback) |
| Kotlin: Android | [ocdb-kotlin](https://github.com/opencampingdb/ocdb-kotlin#readme) (beta) | [`places`](https://github.com/opencampingdb/ocdb-kotlin#quickstart) | [`feedback`](https://github.com/opencampingdb/ocdb-kotlin#send-feedback) |

To read, an SDK does steps 1 to 3 and step 5 below for you: it downloads and
checks the release, keeps a copy, updates it when a new release is out and
finds places near a point, offline too. A beta may still change its calls
between minor versions. In any other language, follow the steps below.

In Node:

```sh
npm install @opencampingdb/ocdb-js
```

```ts
import { openPlaces } from "@opencampingdb/ocdb-js/places";
import { nodeFileStorage } from "@opencampingdb/ocdb-js/places/node";

// Places to stay, less hostels, cabins and motels
const camping = ["free_camp", "paid_campground", "caravan_park", "national_park_campsite", "state_forest_campsite",
  "reserve_campsite", "showground", "campground", "farm_stay"] as const;

const places = await openPlaces({ storage: nodeFileStorage("./ocdb") });
for (const { place, distanceKm } of places.near(-37.1, 142.4, { radiusKm: 30, kinds: camping, limit: 10 })) {
  if (place.status === "closed") continue;
  console.log(`${distanceKm.toFixed(1)} km`, places.displayName(place).text, place.standing === "shown" ? "(not checked yet)" : "");
}
console.log(places.attribution);
```

On iOS and Android, open the SQLite database instead.
[Reading places](https://github.com/opencampingdb/ocdb-js/blob/main/docs/places.md)
covers that, storage and shipping a copy with the app, and
[examples/expo](https://github.com/opencampingdb/ocdb-js/tree/main/examples/expo)
is a working app. An app on `@opencampingdb/places` or
`@opencampingdb/feedback` changes only its import names:
[Moving from the two packages](https://github.com/opencampingdb/ocdb-js/blob/main/docs/moving.md).

## 1. Fetch the manifest

```
GET https://github.com/opencampingdb/data/releases/latest/download/manifest.json
```

GitHub answers with a redirect, so follow redirects. The manifest names the
release (`data_version`), the record format (`format_version`) and each file
with its `url`, `bytes` and `sha256`. If `format_version` is higher than the
one your app was written for (13 today), keep the data you have and stop:
the records have changed in a way your app cannot read.

## 2. Download and check the places

Download `places.ndjson.gz` from the manifest's `places.url`. Check that its
length equals `bytes` and that the SHA-256 of the downloaded bytes, as
lowercase hex, equals `sha256`. If either differs, throw it away and keep
what you had. Then gunzip it: each line is one place as JSON.

## 3. Find places near a point

This Python script, with nothing beyond the standard library, does steps 1
to 3 and lists the 10 places to stay nearest a point:

```python
import gzip, hashlib, json, math, urllib.request

MANIFEST = "https://github.com/opencampingdb/data/releases/latest/download/manifest.json"
READS_FORMAT = 13  # the format_version this code was written for

manifest = json.load(urllib.request.urlopen(MANIFEST))
if manifest["format_version"] > READS_FORMAT:
    raise SystemExit("newer format: keep the data you have")

entry = manifest["places"]
data = urllib.request.urlopen(entry["url"]).read()
if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
    raise SystemExit("damaged download: keep the data you have and try later")
places = [json.loads(line) for line in gzip.decompress(data).decode("utf-8").splitlines()]

def km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))

lat, lon = -37.1, 142.4  # the point to search near
NOT_CAMPING = {"backpacker_hostel", "roofed_accommodation"}  # hostels, cabins and motels
stays = [p for p in places
         if p["group"] == "overnight" and p["kind"] not in NOT_CAMPING and p["status"] != "closed"]
for p in stays:
    p["km"] = km(lat, lon, p["location"]["lat"], p["location"]["lon"])
for p in sorted(stays, key=lambda p: p["km"])[:10]:
    title = p.get("name") or (p.get("label") or {}).get("text") or p["kind"]
    note = "  [not checked yet]" if p.get("standing") == "shown" else ""
    print(f"{p['km']:5.1f} km  {title}  ({p['kind']}, {p['id']}){note}")
print(manifest["attribution"])
```

It prints something like:

```
  2.2 km  Smiths Mill Campground  (national_park_campsite, ocdb_01M66ES91JK3ASCVRYVGCPV36P)
  6.5 km  National park campsite in Grampians National Park, 18.0 km W of Halls Gap  (national_park_campsite, ocdb_01M66ESBZ4Y0PCV3V03VJ1PY08)
  8.4 km  Werdug Hike-in Campground  (national_park_campsite, ocdb_01M66ESG7QSFJVFEV1X37A1JCJ)
© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia
```

What to know about each record:

- `id` is stable and never reused. Link your own data (favourites, notes,
  trips) to it.
- `group` is the family of place: `overnight` (places to stay), `utility`,
  `services`, `attraction`, `emergency` or `transport`. `kind` says what
  the place is. Show a kind you do not know under its group. `overnight`
  also holds `backpacker_hostel` and `roofed_accommodation` (cabins and
  motels): leave those two kinds out to show camping only, as the script
  does. [Kinds and groups](docs/connecting/owners-and-kinds.md#kinds-and-groups)
  lists every kind.
- `standing` `shown` marks a place nobody has checked yet: one a traveller
  added in an app, or one found only in another open dataset (Overture).
  Its name or location may be wrong, and it can duplicate a checked place
  nearby. Show it with a "not checked yet" label and let people hide such
  places. `confirmed` means two travellers near it have found it there. A
  place without `standing` is from OpenStreetMap, contributed, from
  community reports or checked by a person.
- About half of all places, and about one place to stay in nine, have no
  `name`. Most places to stay without one have a `label`, such as
  "Campground by Black Bobs Creek": show its `text` in place of a name, but
  never as the place's name. For other places, show the kind.
- Every fact in `facts` is optional. A missing fact means "not known", not
  "no". Ignore fields and facts you do not know: new ones are added without
  notice.
- `status` `reported_closed` means a traveller said it has closed and it is
  not confirmed yet: show it as a warning, not hidden.
- A place with `entry` `private`, or kind `farm_stay`, is private property.
  Say so, and tell people to book with the owner first.

### Or use SQLite

Each release also comes as an SQLite database, `ocdb.sqlite.gz` (the
manifest's `database` entry). Check and gunzip it the same way, then query
it directly:

```sh
sqlite3 ocdb.sqlite "SELECT id, coalesce(name, json_extract(record, '$.label.text'), kind) AS title, kind
  FROM places
  WHERE \"group\" = 'overnight' AND status != 'closed'
    AND lat BETWEEN -37.2 AND -37.0 AND lon BETWEEN 142.3 AND 142.5
  ORDER BY (lat + 37.1) * (lat + 37.1) + (lon - 142.4) * (lon - 142.4)
  LIMIT 10"
```

The `ORDER BY` sorts roughly by distance. Work out the true distance in your
app if you show it. Add `AND kind NOT IN ('backpacker_hostel', 'roofed_accommodation')`
for camping only, and read the `standing` column to label places not
checked yet.

### Types for your language

- TypeScript: `@opencampingdb/ocdb-js/places` includes the types of a place
  record.
- Swift and Kotlin: the native packages include them. To read a record
  without a package, releases attach `OpenCampingDBPlace.swift` (Codable)
  and `OpenCampingDBPlace.kt` (kotlinx.serialization), generated from the
  Connecting-app schema below. Download them from the
  [latest release](https://github.com/opencampingdb/data/releases/latest).
  A release built on a night the generator could not run has none: take
  them from an earlier release. Older releases' files make the source of a
  fact and `vehicle_access` closed enums, which refuse a whole record over a
  value they do not know. Newer files make them strings: compare them with
  `"osm"` and `"heavy_vehicles_only"`.
- Any language: `place.connecting.schema.json`, attached to recent
  releases and served at https://opencampingdb.github.io/schema/place.connecting.schema.json,
  checks a record and allows fields your app does not know yet.

## 4. Show the attribution

Every screen that shows the data, a map, a list or a place page, must show
this line where people see it without looking for it, linked to
`https://www.openstreetmap.org/copyright` and
`https://github.com/opencampingdb/data`:

```
© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia
```

The manifest's `attribution` field holds it. [Attribution](docs/connecting/attribution.md)
says where to put it on each kind of screen and when a phone app may show a
shorter line, and the [licence page](docs/connecting/licence.md) says what
else the licences ask.

## 5. Stay current and work offline

- Store the `data_version` you have. Once a day, fetch the manifest and
  download again only when its `data_version` differs. Never poll more often
  than once an hour.
- Swap in new files only after they pass their checks, and keep the last
  good copy until then.
- Releases are on GitHub only, with no mirror. Cache what you download and
  ship a copy of a recent release inside your app, so an outage delays
  updates and never empties your map.
- Only the newest 60 releases are kept. Always start from the manifest and
  never store file URLs for later.
- When two records of one place are merged, the dropped id is listed in
  `merged.ndjson.gz` with the id it became. Move anything you stored under
  the old id.

The SDKs keep their copy current by themselves. A JavaScript app with an
SQLite library of its own can use `createReleaseUpdater` from
`@opencampingdb/ocdb-js/feedback`, which applies the changesets
(see [the SQLite database and changesets](docs/connecting/sqlite-and-changesets.md#changesets)).

## Where to go next

| Page | What it covers |
|---|---|
| [Format versions and updates](docs/connecting/format-and-updates.md) | The manifest, format versions and their changelog, checking files, staying current, merged places, caching and shipping a copy |
| [The SQLite database and changesets](docs/connecting/sqlite-and-changesets.md) | Every table, column and index of `ocdb.sqlite.gz`, and updating it with changesets |
| [Facts reference](docs/connecting/facts.md) | What each field and fact means and how to show it, with a table of every fact, its type and its OSM tag |
| [Owners and kinds](docs/connecting/owners-and-kinds.md) | Verified owners, private property and farm stays, and every kind and group |
| [Attribution](docs/connecting/attribution.md) | The attribution line, where to show it, and photo credits |
| [Sending feedback](docs/connecting/feedback.md) | The SDKs and intake: reports, reviews, checks and recent places |
| [Licences](docs/connecting/licence.md) | What the licences ask of an app, and when share-alike reaches its own data |
| [Rules for AI agents](docs/connecting/for-agents.md) | The rules above as a checklist for an AI coding agent building a Connecting app |
| [llms.txt](llms.txt) | An index of these pages for AI agents |
| [schema/](schema/) | The JSON Schemas of the records, and the kinds |

## Where the old sections went

Links to the numbered sections of the earlier guide land here. Each
section now lives on its own page:

| Old section | Now |
|---|---|
| <a id="1-download"></a>1. Download | [The manifest](docs/connecting/format-and-updates.md#the-manifest) |
| <a id="format-versions"></a>Format versions | [Format versions](docs/connecting/format-and-updates.md#format-versions) |
| <a id="fetch-the-files"></a>Fetch the files | [Fetch the files](docs/connecting/format-and-updates.md#fetch-the-files) |
| <a id="2-check-the-files"></a>2. Check the files | [Check the files](docs/connecting/format-and-updates.md#check-the-files) |
| <a id="3-stay-current"></a>3. Stay current | [Stay current](docs/connecting/format-and-updates.md#stay-current) |
| <a id="redirect-merged-places"></a>Redirect merged places | [Redirect merged places](docs/connecting/format-and-updates.md#redirect-merged-places) |
| <a id="the-sqlite-database"></a>The SQLite database | [The SQLite database](docs/connecting/sqlite-and-changesets.md#the-sqlite-database) |
| <a id="changesets"></a>Changesets | [Changesets](docs/connecting/sqlite-and-changesets.md#changesets) |
| <a id="4-use-the-records"></a>4. Use the records | [Facts reference](docs/connecting/facts.md) |
| <a id="owners-and-private-property"></a>Owners and private property | [Owners and private property](docs/connecting/owners-and-kinds.md#owners-and-private-property) |
| <a id="kinds-and-groups"></a>Kinds and groups | [Kinds and groups](docs/connecting/owners-and-kinds.md#kinds-and-groups) |
| <a id="mapped-facts-and-extensions"></a>Mapped facts and extensions | [Mapped facts and extensions](docs/connecting/facts.md#mapped-facts-and-extensions) |
| <a id="5-show-the-attribution"></a>5. Show the attribution | [Attribution](docs/connecting/attribution.md) |
| <a id="6-send-feedback"></a>6. Send feedback | [Sending feedback](docs/connecting/feedback.md) |
| <a id="install-the-sdk"></a>Install the SDK | [Install the SDK](docs/connecting/feedback.md#install-the-sdk) |
| <a id="the-intake"></a>The intake | [The intake](docs/connecting/feedback.md#the-intake) |
| <a id="recent-places-and-changes"></a>Recent places and changes | [Recent places and changes](docs/connecting/feedback.md#recent-places-and-changes) |
| <a id="what-happens-to-feedback"></a>What happens to feedback | [What happens to feedback](docs/connecting/feedback.md#what-happens-to-feedback) |
