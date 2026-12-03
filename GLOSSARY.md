# Open Camping DB

An open dataset of places to camp and stop, built from OpenStreetMap and from what travellers, owners and contributors report.

## Using the data

**Connecting app**:
An app that reads Open Camping DB releases, and may send feedback through the SDK.
_Avoid_: consumer, client, integrator

## Places

**Place to stay**:
A place of one of the overnight kinds, where travellers can spend the night.
_Avoid_: campsite, accommodation (for the whole group)

**Town**:
A city, town or village as OpenStreetMap names it. A place's nearest town within 50 km is its locality.
_Avoid_: suburb, hamlet (these do not count)

**Council area**:
The local government area a place lies in: a council, shire, city or municipality, or an unincorporated area, as OpenStreetMap's admin level 6 boundaries draw it. Held as the fact lga.
_Avoid_: region, district

**Label**:
A description the release gives a place to stay that has no name of its own, from what it lies in or beside: "Campground by Black Bobs Creek". It is never a name, and never goes to OpenStreetMap as one.
_Avoid_: generated name, title, made-up name

## Facts and where they come from

**Fact**:
One thing known about a place, such as whether it has toilets or what it costs. A missing fact means not known, never no.
_Avoid_: attribute, amenity, feature (for the data)

**Mapped fact**:
A fact the dataset can fill from an OpenStreetMap tag. Whether a fact is mapped says nothing about where one place's value came from.
_Avoid_: OSM fact, OSM field

**Fact source**:
Where one place's value for a fact came from: OpenStreetMap, a traveller's report, a contributor, the verified owner, a community report, Overture Maps or a rule.
_Avoid_: origin, provenance (for a single value)

**Gap fill**:
A value from Overture Maps for a fact, name or other value the place has from no other source. Any value from another source replaces it, and Overture's dates never decide which value wins.
_Avoid_: default, fallback

**Overture match**:
The one Overture Maps place that strongly matches a named place: its category fits the kind, it is within 100 m, its name is close and its confidence high, and no other Overture place passes. Only an Overture match or a name source gives gap fills.
_Avoid_: link, conflation

**Name source**:
The one confident Overture Maps place inside or near an unnamed place's outline whose category fits the kind. It gives the place its name, and gap fills as an Overture match does.
_Avoid_: Overture match (for an unnamed place), name match

**Overture candidate**:
A camping place Overture Maps lists that the dataset lacks. It is published, with no OpenStreetMap link and as not checked yet, only after the rules and the AI reviewer pass it.
_Avoid_: Overture place (for one we publish), import

**Nearby fact**:
A fact worked out from another OpenStreetMap object inside or near the place, such as the nearest beach or a pub inside a caravan park.
_Avoid_: derived fact

**Rule fact**:
A value set from a place's kind when no source gives one, such as toilets at a public toilet. Any reported value wins over it.

**Extension**:
A fact, kind or value the dataset holds that OpenStreetMap has no tag or value for. It is kept as the dataset's own, never dropped or forced into an OpenStreetMap tag.
_Avoid_: custom field, extra data

**Proposable extension**:
An extension a mapper could check at the place, and so a candidate for a new OpenStreetMap tag.

**Retired fact**:
A fact that takes no new values because another fact now holds its information. Values already in the data stay valid.
_Avoid_: deleted fact, removed fact

**Open Camping DB only**:
An extension that is an opinion or a personal account, such as scenery or a review, which OpenStreetMap can never hold.
_Avoid_: private fact

## Quality

**Out of spec**:
A value that the reference OpenStreetMap names for its tag refuses, such as opening hours its reference implementation can't read. A value that only draws a style warning is not out of spec.
_Avoid_: invalid (for a warning), bad data

**First-hand report**:
A report from a traveller who was at the place in the last month: the app saw them nearby, or they said so.
_Avoid_: verified report

## Cost

**Fee**:
The fact that says whether staying costs money: free, fees apply or by donation.
_Avoid_: price, cost category

**Charge**:
A price a place publishes, on its sign or website, written in OpenStreetMap's charge syntax (`57 AUD/night`).
_Avoid_: fee, rate

**Fee report**:
What one traveller said they paid a night, for one kind of site, in one month. No longer collected: a charge report replaces it.
_Avoid_: fee, price report

**Charge report**:
A traveller's report of the price a place publishes, on its sign or website, as a charge fact.
_Avoid_: fee report, price paid
