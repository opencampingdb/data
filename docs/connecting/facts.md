# Facts reference

What each field and fact of a place record means and how to show it.
[Every fact](#every-fact) lists each fact with its type, its class and its
OSM tag. The schemas in [schema/](../../schema/) are the contract.

## Reading the records

Some points to keep in mind:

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
  Let travellers report a review (see [sending feedback](feedback.md)).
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
  beside each photo (see [attribution](attribution.md#commons-photos)) and load only `thumb` and `full`, which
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
  places list (see [recent places and changes](feedback.md#recent-places-and-changes)).
- `moderator` is only on a place a traveller added: a person's `restore` or
  `hide`, with the time, which wins over the reports and checks before it.
  Apps need not read it: `standing` already reflects it.
- `fact_sources` says where each fact came from: `osm`, `feedback` (from apps),
  `contributed` (given directly to Open Camping DB under the ODbL), `owner`
  (the place's verified owner), `community_report` (anonymous community
  reports from public camping groups, imported by a person; see below),
  `overture` (a gap fill from Overture Maps; see below),
  `rule` (set by a documented rule, not reported by anyone; see below) or
  `gnaf` (an address taken from official address data; see below). It may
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
  each one, and [schema/fact_rules.json](../../schema/fact_rules.json) lists them:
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
  OpenStreetMap. A report that confirms or corrects it is welcome (see [sending feedback](feedback.md)).
- A place to stay can also be closed by a rule. The name rules in
  `status_rules` close one whose name says it can't be stayed at:
  `name:closed` (closed, former, disused, abandoned), `name:no_camping` (no
  camping, prohibited), `name:office` (a name ending in Office, except roofed
  accommodation) and `name:event_only` (stallholders, volunteers, organisers,
  performers, volunteer camping, temporary camping only). Such a place has
  `status` `closed` with the source `rule` for `status`, and its rule under
  `fact_rules.status`. Show it as "Closed, going by its name". A status from
  any source wins, and once a mapper renames the place it is released open
  again.
- `address` is completed for every place in Australia from official data
  published by Geoscape Australia: the suburb and state of the suburb or
  locality the place lies in (Administrative Boundaries), and the postcode
  from the street addresses of that suburb (G-NAF). A number and street come
  from G-NAF only when the place sits on one street address: exactly one
  inside its mapped outline, or, for a place to stay, a service or an
  emergency place mapped as a point, one within 25 m with no other close by.
  A number is never guessed, so a bush camp or a lookout has a suburb, state
  and postcode only, with no `street` or `place`. A place with no address
  gets the whole G-NAF address, with source `gnaf`. An address from Overture
  on that street takes the official suburb, state and postcode. An address from any other
  source, or from Overture on another street (its pin may be far from its
  address), keeps its values: a missing suburb, state or postcode is filled
  (state and postcode only when its suburb is the official one or missing),
  and so is a missing number on the same street. Addresses are rebuilt
  monthly, and a place that moves keeps only its own address until then.
  A `gnaf` address has no `fact_dates` entry: it is reference data, not a
  report of the place.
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
- Other facts hold a value. [schema/place.schema.json](../../schema/place.schema.json)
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
  syntax (`$12`). The JavaScript SDK's `parseCharge` reads a value and returns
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
- `entrances` says where a place that is an OSM area is entered from the
  road, for an app that aims street imagery or directions at the way in
  rather than at the place's location. It is a list of entries such as
  `{"lat": -38.741764, "lon": 143.675319, "source": "road_join",
  "osm_node": 4327926598}`. An entry with `source` `entrance` is a node
  tagged `entrance=*` on the place's outline, with the tag's value as
  `entrance` (`main`, `yes`, `service` and so on). When the outline has
  none, each entry with `source` `road_join` is where a driveway or track
  inside the place meets a public road. A caravan park with two driveways
  has two, and the list does not say which is the main way in: pick the
  one that suits, such as the one nearest the street imagery you found.
  Places drawn in OSM as a single point have none. Its source is always
  `osm` and fact reports cannot set it.
- `locality` is the nearest OSM town to the place: a node tagged
  `place=city`, `place=town` or `place=village` with a name, within 50 km,
  as `{"name": "Winton", "osm_id": 247811870, "type": "town", "distance_m":
  4120}`. `distance_m` is the straight-line distance to the town's node,
  rounded to 10 m, and `osm_id` matches the `localities` table (see [the SQLite database](sqlite-and-changesets.md)).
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

## Mapped facts and extensions

Every fact in [schema/place.schema.json](../../schema/place.schema.json) except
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

## Every fact

Each fact in [schema/place.schema.json](../../schema/place.schema.json), in
the schema's order. Class is `x-ocdb-class` and OSM is `x-osm`, as
[mapped facts and extensions](#mapped-facts-and-extensions) explains. A
blank meaning is the plain meaning of the OSM tag. The schema wins wherever
this table and the schema differ.

<!-- facts-table:start (written by tools/facts-table) -->
| Fact | Value | Class | OSM | Meaning |
|---|---|---|---|---|
| `fee` | `true`, `false`, `"donation"` | mapped | fee | true when there is a charge, false when free, donation when payment is by donation (OSM fee=donation). |
| `power` | boolean | mapped | power_supply |  |
| `pets` | `"yes"`, `"leashed"`, `"no"`, `"seasonal"` | mapped | dog; dog:conditional | Dogs: yes, leashed, no, or seasonal (allowed only in some months). |
| `vehicle_access` | `"heavy_vehicles_only"` | mapped | hgv, motorcar, motor_vehicle, access | Who may use the place, when it is restricted to some vehicles. heavy_vehicles_only: only heavy vehicles (trucks) may stop, and others can be fined. From OSM hgv=designated with motorcar=no or motor_vehicle=no, or access=no with hgv=yes or designated. More values may be added later. |
| `pets_months` | string | mapped | dog:conditional | Only with pets seasonal: the months dogs are allowed, one OSM month range of two different months, such as May-Sep or Dec-Feb (a range may wrap the year end). A single month or a list is not allowed. From OSM dog:conditional=yes @ (May-Sep), which it converts to and from directly. |
| `tents` | boolean | mapped | tents |  |
| `caravans` | `true`, `false`, `"offroad"` | mapped | caravans | Caravans may stay: true, false, or offroad (only off-road caravans get in). |
| `toilets` | boolean | mapped | toilets |  |
| `showers` | boolean | mapped | shower |  |
| `drinking_water` | boolean | mapped | drinking_water |  |
| `dump_station` | boolean | mapped | sanitary_dump_station | A dump station on site (OSM sanitary_dump_station=yes/no). On a place to stay, sanitary_dump_station=customers is true too: guests may use it. |
| `max_stay` | string | mapped | maxstay |  |
| `opening_hours` | string | mapped | opening_hours |  |
| `charge` | string | mapped | charge | What a standard site costs, as the place publishes it: OSM charge=\*, such as 57 AUD/night (&lt;amount&gt; &lt;ISO 4217 code&gt;[/&lt;unit&gt;][/&lt;time unit&gt;]). A value from OSM is kept as OSM has it, even when it is out of that syntax. |
| `charge_conditional` | string | mapped | charge:conditional | Exceptions to charge, such as a season: OSM charge:conditional=\*, such as 75 AUD/night @ (Dec-Jan). Kept as OSM has it. |
| `charge_powered` | string | proposable | charge:powered_site=\* | What a powered site costs, in the syntax of charge. A proposable extension: OSM has no tag for it, and charge:powered_site is only the form one might take. |
| `website` | string | mapped | website; contact:website |  |
| `phone` | string | mapped | phone; contact:phone |  |
| `access` | `"2wd"`, `"awd"`, `"4wd"`, `"unknown"` | mapped | 4wd_only | Road access: the vehicle needed to get there. |
| `entry` | `"public"`, `"customers"`, `"permit"`, `"private"` | mapped | access | Who may stay, from OSM access=\*. |
| `wheelchair` | boolean | mapped | wheelchair | Wheelchair accessible (OSM wheelchair=yes/no). |
| `generators` | boolean | proposable | generators=yes/no | Generators allowed. |
| `motorhomes` | boolean | mapped | motorhome | RVs and motorhomes can get in and stay (OSM motorhome=yes/no). |
| `camper_trailers` | boolean | proposable | camper_trailer=yes/no | Camper trailers can get in and stay. |
| `motorbikes` | boolean | mapped | motorcycle; motor_vehicle | Motorbikes may enter: a permission, not whether the way in suits one. From OSM motorcycle, or motor_vehicle when motorcycle is absent. |
| `big_rigs` | boolean | proposable | big_rigs=yes/no | Big rigs and buses 10 m and longer can get in and turn around. |
| `non_drinking_water` | boolean | proposable | non_drinking_water=yes/no | Water that is not safe to drink is available. |
| `laundry` | boolean | mapped | washing_machine | Laundry (OSM washing_machine=yes/no). |
| `kitchen` | boolean | mapped | kitchen | Camp kitchen (OSM kitchen=yes/no). |
| `bbq` | boolean | mapped | bbq | Barbecues (OSM bbq=yes/no). |
| `drive_through` | boolean | proposable | drive_through_sites=yes/no | Drive-through (pull-through) sites. |
| `ensuite_sites` | boolean | proposable | ensuite=yes/no | Sites with their own ensuite. |
| `bins` | boolean | mapped | bin | Rubbish bins (OSM bin=yes/no). |
| `picnic_tables` | boolean | mapped | picnic_table | Tables (OSM picnic_table=yes/no). |
| `campfires` | boolean | mapped | openfire | Open fires allowed in fire pits (OSM openfire=yes/no). |
| `cabins` | boolean | mapped | cabins | Cabins or other on-site accommodation (OSM cabins=yes/no). |
| `pub` | boolean | mapped | amenity=pub inside the place's area | A pub or hotel on site. From OSM true when an amenity=pub lies inside the place's area, never false. |
| `swimming` | boolean | proposable | swimming=yes/no | Swimming at or next to the place. |
| `fishing` | boolean | mapped | fishing | Fishing at or next to the place (OSM fishing=yes/no). |
| `walking_tracks` | boolean | proposable | walking_tracks=yes/no | Walking tracks start at or near the place. |
| `scenery` | boolean | ocdb_only |  | Good scenery. |
| `wildlife` | boolean | ocdb_only |  | Wildlife to see. |
| `playground` | boolean | mapped | playground | Playground (OSM playground=yes/no). |
| `games_room` | boolean | proposable | games_room=yes/no | TV or games room. |
| `shade` | boolean | proposable | shade=yes/no | Shade over the sites. |
| `cycling_tracks` | boolean | proposable | cycling_tracks=yes/no | Cycling tracks at or near the place. |
| `offroad_tracks` | boolean | proposable | 4wd_tracks=yes/no | 4WD tracks at or near the place. |
| `boat_ramp_nearby` | boolean | proposable | boat_ramp_nearby=yes/no | A boat ramp nearby. |
| `near_road` | boolean |  |  | Close to a road, so road noise carries. |
| `telstra_signal` | boolean | proposable | mobile_signal:telstra=yes/no | Telstra mobile signal. |
| `mobile_signal` | boolean | proposable | mobile_signal=yes/no | Mobile signal on networks other than Telstra. |
| `wifi` | boolean | mapped | internet_access | Wi-Fi (OSM internet_access=wlan/yes/no). |
| `tv_reception` | boolean | proposable | tv_reception=yes/no | Good TV reception. |
| `pet_sitting` | boolean | proposable | pet_sitting=yes/no | Pet sitting offered. |
| `fuel` | boolean | mapped | amenity=fuel inside the place's area | Fuel sold on site. From OSM true when an amenity=fuel lies inside the place's area, never false. |
| `lpg` | boolean | proposable | lpg_bottles=yes/no | LPG gas bottle refill or swap on site. Not from OSM fuel:lpg, which is LPG at the pump (see fuels). |
| `fuels` | list of `"diesel"`, `"unleaded_91"`, `"e10"`, `"unleaded_95"`, `"unleaded_98"`, `"e85"`, `"adblue"`, `"lpg"` | mapped | fuel:\* | Fuels sold (OSM fuel:\*=yes), in this order: diesel, unleaded_91, e10, unleaded_95, unleaded_98, e85, adblue, lpg. lpg here is LPG at the pump. |
| `air` | boolean | mapped | compressed_air | Air for tyres (OSM compressed_air=yes/no). |
| `hot_water` | boolean | mapped | hot_water; shower=hot/cold | Hot water in the showers or basins (OSM hot_water=yes/no, or shower=hot/cold when hot_water has no value). |
| `toilet_type` | `"flush"`, `"pit"`, `"chemical"`, `"dry"` | mapped | toilets:disposal | How the toilets work (OSM toilets:disposal): flush, pit, chemical, or dry (composting or bucket). |
| `operator` | string | mapped | operator | Who runs the place: a council, a parks agency, a company (OSM operator). |
| `car_wash` | boolean | mapped | amenity=car_wash inside the place's area | Car or caravan wash. From OSM true when an amenity=car_wash lies inside the place's area, never false. |
| `vehicle_storage` | boolean | proposable | vehicle_storage=yes/no | Vehicle or caravan storage. |
| `self_contained_only` | boolean | proposable | self_contained_vehicles=only | Only self-contained vehicles may stay. |
| `crocodiles` | boolean | mapped | hazard=crocodile(s) or hazard:animal=crocodile(s), on the place or within 1 km | Crocodiles in nearby water. From OSM when the place, or a hazard within 1 km, has hazard=crocodile(s) or hazard:animal=crocodile(s). |
| `sharks` | boolean | proposable | hazard=shark on a warning sign or beach, read within 1 km | Sharks in nearby water. |
| `marine_stingers` | boolean | proposable | hazard=jellyfish on a warning sign or beach, read within 1 km | Box jellyfish, Irukandji or other dangerous jellyfish in nearby water, at least in season. |
| `seasonal_closure` | boolean | retired | opening_hours (month ranges) | Closed for part of each year. Retired: the open months in opening_hours replace it. Existing values stay valid and readable, and no new values are taken. Removing it from the release, or turning its values into opening_hours months, is a field removed: the next FORMAT_VERSION after 13 and a format-change issue 7 days before. |
| `dangerous_when_wet` | boolean | proposable | dangerous_when_wet=yes/no | The way in is dangerous or closed when wet. |
| `over_50s` | boolean | mapped | min_age | Only guests 50 and older. |
| `nudist` | boolean | mapped | nudism | A nudist place (OSM nudism=yes/designated). |
| `brand` | `"aspen"`, `"big4"`, `"discovery"`, `"family_parks"`, `"gday"`, `"ingenia"`, `"kui"`, `"nrma"`, `"reflections"`, `"tawk"`, `"yha"`, `"acc"` | mapped | brand | The park chain or club the place belongs to (OSM brand=\*). |
| `address` | object | mapped | addr:\* | The street address (OSM addr:\*). state is an abbreviation, postcode four digits. Has a street or, for a rural address, a place. A released address may hold only suburb, state and postcode, for a place with no street address of its own (pipeline.addresses). |
| `email` | string | mapped | email; contact:email |  |
| `phone_2` | string | mapped | phone; contact:phone (second value) | A second phone number (the second value of OSM phone, then contact:phone). |
| `facebook` | string | mapped | contact:facebook | The place's Facebook page, https only (OSM contact:facebook). |
| `instagram` | string | mapped | contact:instagram | The place's Instagram page, https only (OSM contact:instagram). |
| `tiktok` | string | mapped | contact:tiktok | The place's TikTok page, https only (OSM contact:tiktok). |
| `x` | string | mapped | contact:twitter | The place's X (Twitter) page, https only (OSM contact:twitter). |
| `booking_url` | string | mapped | website:booking; reservation:website | Where to book, https only: from the owner, or from OSM website:booking, then reservation:website. Sync never replaces an owner's value. |
| `booking_required` | boolean | mapped | reservation | true when guests must book before arriving (OSM reservation=required), false when bookings are not taken (OSM reservation=no). |
| `nearest_beach` | object | mapped | natural=beach within 5 km | The nearest OSM natural=beach within 5 km of the place's location, from the extract only. distance_m is to the nearest point of the beach (0 inside it), rounded to 10 m. |
| `nearest_boat_ramp` | object | mapped | leisure=slipway within 5 km | The nearest OSM leisure=slipway within 5 km of the place's location, other than the place itself, from the extract only. distance_m is to the nearest point of the boat ramp (0 inside it), rounded to 10 m. |
| `nearest_major_road` | object | mapped | highway=motorway/trunk/primary/secondary (and _link), or a oneway tertiary, within 500 m | The nearest OSM major road within 500 m of the place's location, from the extract only: a highway=motorway, trunk, primary or secondary way, their _link roads, or a one-way tertiary road. distance_m is to the nearest point of the road's line, rounded to 10 m. name is the road's name, or its ref when it has no name. Separate from near_road, a traveller's report that road noise carries. |
| `entrances` | list of object | mapped | entrance=\* nodes on the outer edge, or where a highway=service/track/unclassified/residential/living_street/road way inside the outline meets a public road | Where a place that is an OSM area (a closed way or multipolygon) is entered from the road, from the extract only, for apps that aim street imagery or directions at the way in rather than the place's location. Each entry is a node within 5 m of the outline's outer edge tagged entrance=\* (not the edge of a hole, such as a building) (source entrance, with the tag's value), or, when the outline has none, a node within 30 m of the outline where a vehicle way that runs inside the area meets a public road that does not (source road_join). A place may have several and the list does not say which is the main way in: an app picks one. Sorted with entrance=main first, then by node id, at most 8. Places that are a single point have none. |
| `locality` | object | mapped | place=city/town/village (a node) within 50 km | The nearest OSM locality to the place's location within 50 km, from the extract only: a node tagged place=city, town or village with a name. distance_m is the great circle distance to the node, rounded to 10 m. type is the node's place value. |
| `lga` | object | mapped | boundary=administrative + admin_level=6 (a relation) the place lies in | The local government area (council, shire, city or municipality) the place's location lies in, from the extract only: the name and relation id of the OSM boundary=administrative, admin_level=6 relation around it. |
| `protected_area` | object | mapped | boundary=protected_area/national_park, leisure=nature_reserve, or landuse=forest named State Forest (an area) the place lies in | The smallest named protected area the place's location lies in, from the extract only: an OSM area (a closed way or a multipolygon) tagged boundary=protected_area, boundary=national_park or leisure=nature_reserve, or landuse=forest with State Forest in its name. name is as tagged. For describing a place that has no name of its own. |
| `nearest_waterway` | object | mapped | waterway=river/stream/creek/canal/brook (a named way) within 200 m | The nearest named OSM way tagged waterway=river, stream, creek, canal or brook within 200 m of the place's location, from the extract only. distance_m is to the nearest point of the line, rounded to 10 m. For describing a place that has no name of its own. |
| `nearest_feature` | object | mapped | natural=water/beach/bay/peak/waterfall/spring/gorge/cave_entrance/cape/wetland within 300 m, else place=locality/hamlet (a node) within 1 km | The nearest named OSM natural feature within 300 m of the place's location, as a node or an area: natural=water, beach, bay, peak, waterfall, spring, gorge, cave_entrance, cape or wetland. When there is none, the nearest named place=locality or place=hamlet node within 1 km. From the extract only. type is the natural or place value. distance_m is to the nearest point of the feature (0 inside an area), rounded to 10 m. For describing a place that has no name of its own. |
| `water_type` | `"tank_fill"`, `"fountain"` | mapped | amenity=water_point/drinking_water | For a drinking_water_point: tank_fill (a tap for filling tanks, amenity=water_point) or fountain (amenity=drinking_water). |
<!-- facts-table:end -->
