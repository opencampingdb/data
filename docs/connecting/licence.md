# Licences for Connecting apps

What the licences ask of an app that reads Open Camping DB releases, in plain
words, for the common cases. This page is not legal advice. The licence
texts are what bind, and where this page and a licence text differ, the
licence text wins. For a case this page does not cover, read the licence
texts or ask a lawyer.

## Which licence covers what

| What | Licence | Text |
|---|---|---|
| The database: the places, reviews, merged ids, Commons matches and the SQLite database of each release | Open Database License (ODbL) 1.0 | [LICENSE](../../LICENSE), [opendatacommons.org/licenses/odbl/1-0](https://opendatacommons.org/licenses/odbl/1-0/) |
| Any rights in the individual contents of the database | Database Contents License (DbCL) 1.0 | [LICENSE-CONTENTS](../../LICENSE-CONTENTS), [opendatacommons.org/licenses/dbcl/1-0](https://opendatacommons.org/licenses/dbcl/1-0/) |
| The OpenStreetMap data inside it | ODbL 1.0, © OpenStreetMap contributors | [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright) |
| Values whose fact source is `overture` | The licences of their Overture Maps sources: CDLA Permissive 2.0, the Apache License 2.0 (Foursquare) and CC0 1.0 | [LICENSE-CDLA-PERMISSIVE-2.0](../../LICENSE-CDLA-PERMISSIVE-2.0), [LICENSE-APACHE-2.0](../../LICENSE-APACHE-2.0), [NOTICE](../../NOTICE) |
| Address values from G-NAF and Geoscape's suburb boundaries (the source `gnaf`, and suburbs, states, postcodes and numbers the release adds to other addresses) | G-NAF: the Open G-NAF End User Licence Agreement, CC BY 4.0 with one restriction: it must not be used to compile addresses for sending mail unless each is verified as able to receive mail from another source. Suburb boundaries: CC BY 4.0. Both © Geoscape Australia | [NOTICE](../../NOTICE), [creativecommons.org/licenses/by/4.0](https://creativecommons.org/licenses/by/4.0/) |
| The kind codes, labels and groups in `schema/kinds.json` with `"origin": "otwd"` | Apache License 2.0 | [LICENSE-APACHE-2.0](../../LICENSE-APACHE-2.0), [NOTICE](../../NOTICE) |
| Photos linked from `commons.ndjson.gz` | Each photo's own licence (CC0, public domain, CC BY or CC BY-SA), named in its `licence` field. The photos stay on Wikimedia Commons and are not part of the database | each photo's `licence_url` |

[NOTICE](../../NOTICE) holds every notice the sources ask to be kept. Each
release carries `LICENSE`, `LICENSE-CONTENTS`, `LICENSE-CDLA-PERMISSIVE-2.0`,
`LICENSE-APACHE-2.0` and `NOTICE` beside its data files.

You may use, share and adapt the data, commercially too, as long as you meet
the conditions below.

## What every app must show

Wherever the data appears, show the attribution line, linked to the
OpenStreetMap copyright page and to this repository:

```
© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia
```

[Attribution](attribution.md) says where on each kind of screen, and when a
phone app may show a shorter line. Beside a Commons photo, also show its
`credit` and `licence`.

This project reads the line, shown with its two links, as meeting the
notice the ODbL asks for when a work made from the database is shown to the
public (section 4.3 of the ODbL): it names where the data came from, and the
pages it links to name the licence. Where a link is not possible, show the
two addresses as text beside the line.

### Why a phone app may show a short line

Where space is tight, a phone app may show
`© OpenStreetMap contributors, Open Camping DB`, if tapping it opens a
credits screen as [Attribution](attribution.md#a-short-line-in-phone-apps)
describes. This is how this project reads each licence:

- **OpenStreetMap and this database (ODbL, section 4.3)** ask for a notice
  "reasonably calculated" to make anyone who views the work aware of where it
  came from and of its licence. The OpenStreetMap Foundation's
  [attribution guidelines](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines)
  say people should not have to interact with a map to see the credit, so
  both names show without a tap. The guidelines allow the licence to be
  reached by a link, and an interactive map's credit to fold away after five
  seconds if people can still find the licence information, for example from
  an (i) button.
- **G-NAF and the suburb boundaries** are under CC BY 4.0, and G-NAF's own
  agreement is based on it. Section 3(a)(2) lets the credit be given "in any
  reasonable manner based on the medium, means, and context", and says it may
  be reasonable to link "to a resource that includes the required
  information". The licence does not mention phone apps or say how many taps
  away that may be. This project reads one tap, to a screen inside the app,
  as reasonable.
- **The Overture sources (CDLA Permissive 2.0 and Apache 2.0)** ask for their
  licence texts, and for Apache its notices, with a copy of the data, not for
  a credit on each screen. See the next section.

## Shipping a copy of the data

An app that passes on the database itself, for example by shipping a
release inside the app, offering it for download or handing it out in bulk
from an API, is sharing the database (section 4.2 of the ODbL). Then:

- Keep it under the ODbL, and keep the copyright and licence notices with it.
- Include the licence texts and NOTICE, or links to them, with the copy and
  in the app's documentation or licences screen. Shipping the five licence
  files from the release does this.
- Do not lock the copy away in a way that stops people using it under the
  ODbL, such as encryption or terms that forbid reuse, unless you also give
  the same people a copy without those limits, free of charge and just as
  easy for them to get (section 4.7). As this project reads it, packing an
  unchanged release file inside an app is not such a lock in itself.

The CDLA Permissive 2.0 and the Apache License 2.0 ask the same when the
`overture` values are passed on: include their licence texts, and keep the
Foursquare notice in NOTICE.

## When share-alike reaches your own data

The ODbL separates two things an app makes.

A **produced work** is what the app shows or makes from the data: a map, a
list of places, a place page, a route, a screenshot, a printed guide. A
produced work needs only the attribution line. You may license it however
you like, and share-alike does not apply to it (sections 4.3 and 4.5 b).

A **derivative database** is the database adapted: places or facts added,
changed or corrected, records merged with your own, or a substantial part of
the data taken into a new database. If you use a derivative database in
public, or show the public a produced work made from one, share-alike
applies to that derivative database (sections 4.4 and 4.6):

- It must be under the ODbL (or a compatible licence).
- You must offer anyone who receives it, or sees a produced work made from
  it, a machine readable copy of one of these: the whole derivative
  database, a file of every change you made to this one, or the method that
  makes those changes (such as the algorithm, for changes made by rule).
  Online it must be free of charge. A physical copy may cost no more than a
  reasonable production cost.

Share-alike reaches the adapted database only. Your app's code, design,
text, photos and other content that is not that database stay yours.

Common cases, as this project reads the licence:

| What the app does | Share-alike? |
|---|---|
| Shows places from a release on a map, in lists and on place pages | No: these are produced works. Show the attribution line |
| Keeps a traveller's favourites, notes or trips that point at place ids | No: personal data linked by id does not adapt the database |
| Keeps its own places in a separate table or database, never mixed into the release's records, and shows both side by side | Usually no: the two stay separate databases shown together (a collective database, section 4.5 a). The release part stays under the ODbL |
| Changes, corrects or adds facts to released places, or merges its own places into the release's records, and shows the result to the public | Yes: offer the adapted database, or a file of the changes, under the ODbL |
| Adapts the data for use inside one organisation only, never shown to the public | No: internal use is not public use (section 4.5 c) |
| Sends corrections back as feedback | The corrections become part of Open Camping DB under the ODbL and DbCL, which every traveller agrees to before their first report (see [sending feedback](feedback.md)) |

[The SQLite database and changesets](sqlite-and-changesets.md) shows how to
keep an app's own data in tables of its own, apart from the release tables.
For more cases, the OpenStreetMap Foundation's
[community guidelines](https://osmfoundation.org/wiki/Licence/Community_Guidelines)
explain how the OpenStreetMap community reads the same licence.

## Licence texts

- Open Database License 1.0: [LICENSE](../../LICENSE) and
  [opendatacommons.org/licenses/odbl/1-0](https://opendatacommons.org/licenses/odbl/1-0/)
- Database Contents License 1.0: [LICENSE-CONTENTS](../../LICENSE-CONTENTS)
  and [opendatacommons.org/licenses/dbcl/1-0](https://opendatacommons.org/licenses/dbcl/1-0/)
- Community Data License Agreement Permissive 2.0:
  [LICENSE-CDLA-PERMISSIVE-2.0](../../LICENSE-CDLA-PERMISSIVE-2.0) and
  [cdla.dev/permissive-2-0](https://cdla.dev/permissive-2-0/)
- Apache License 2.0: [LICENSE-APACHE-2.0](../../LICENSE-APACHE-2.0)
- Notices: [NOTICE](../../NOTICE)
