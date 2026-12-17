# Owners and kinds

What owners can change, how to show private property, and the kinds and
groups of place.

## Owners and private property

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
- `farm_stay` is a station, farm, winery or vineyard stay: a camp or
  caravan site whose name says so (from OSM or an Overture candidate), one a
  person confirmed from the place's own website, or private land its owner
  has listed. A farm stay an owner listed always has `osm: null`,
  `entry: "private"`, `booking_required: true`, and a `booking_url` or a
  `phone`. A farm stay from another source has whatever its source says, and
  may have no booking link. Do not show a farm stay as a free camp or a
  public place. Show one with `entry: "private"` as private property and tell
  people to book first, in these words or close to them: "Private property.
  Book with the owner first." Where it has a booking link or phone, show it
  next to any directions.
- Any place with `entry: "private"` is private property. Label it the same
  way.

## Kinds and groups

`kind` says what a place is and `group` says which family it belongs to:
`overnight`, `utility`, `services`, `attraction`, `emergency` or `transport`.
Filter on `group` to show, for example, only places to stay. The kinds are
the 22 site types of the OTWD (Open Touring and Waypoint Database)
vocabulary, plus 11 Open Camping DB extensions.
[schema/kinds.json](../../schema/kinds.json) holds the same list in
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
| `farm_stay` | Farm stay | overnight |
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
[pipeline/README.md](../../pipeline/README.md). A `drinking_water_point` may carry
the fact `water_type`: `tank_fill` for a tap suited to filling tanks, or
`fountain` for a drinking fountain, which often is not.
