# Attribution

What a Connecting app must show, and where. The [licence page](licence.md)
explains why, and what else the licences ask.

## The attribution line

Every screen that shows this data, including a map, a list or a place page,
must show:

```
© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia
```

The manifest's `attribution` field and the `attribution` column of the
`release` table hold the same text, so an app can read it from the release
it shows.

It must be visible without the user going looking for it, for example in the
map corner or at the foot of a place page, and it should link to
`https://www.openstreetmap.org/copyright` and
`https://github.com/opencampingdb/data`. Where a link is not possible, such
as on a share card, a screenshot, a printed page or a video, show the two
addresses as text beside the line.

| Where the data appears | Where to show the line |
|---|---|
| A map | In a corner of the map, on top of it, while the map is on screen |
| A list or search results | At the foot of the list, or in a header that stays on screen |
| A place page | At the foot of the page, or under the place's details |
| A share card, screenshot or export | On the image or in the file itself |
| An app's About or licences screen | As well as the above, never instead of it |

## Licences in the app

The data is under the ODbL 1.0 with contents under the DbCL 1.0 (see
[LICENSE](../../LICENSE), [LICENSE-CONTENTS](../../LICENSE-CONTENTS) and
[NOTICE](../../NOTICE)). If you publicly use or share a database adapted from
this one, for example merged with your own places, that database must also
be offered under the ODbL. The [licence page](licence.md) says when that
applies.

An app that ships a copy of a release inside it, or lets people download
one, should also put the licence texts and NOTICE in its licences screen.
Each release carries them beside the data files: `LICENSE`,
`LICENSE-CONTENTS`, `LICENSE-CDLA-PERMISSIVE-2.0`, `LICENSE-APACHE-2.0` and
`NOTICE`.

## Commons photos

A Commons photo from `commons.ndjson.gz` carries its own credit as well:
show `credit` and `licence` beside or on the photo, link `licence_url` and
`page`, and say if you changed the photo beyond resizing it, for example
`Photo: Jane Doe, CC BY-SA 4.0, via Wikimedia Commons`. A CC BY-SA photo you
crop or edit stays under CC BY-SA. Don't use Wikimedia's logos or suggest
that Wikimedia endorses your app.
