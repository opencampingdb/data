# Attribution

What a Connecting app must show, and where. The [licence page](licence.md)
explains why, and what else the licences ask.

## The attribution line

Every screen that shows this data, including a map, a list or a place page,
must show this line. A phone app may show
[a short line](#a-short-line-in-phone-apps) where space is tight.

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
| A map | In a corner of the map, on top of it, while the map is on screen. A phone app may use the short line, which may fold as described below |
| A list or search results | At the foot of the list, or in a header that stays on screen. A phone app may use the short line, in a bar or header that stays on screen |
| A place page | At the foot of the page, or under the place's details |
| A share card, screenshot or export | On the image or in the file itself |
| An app's About or licences screen | As well as the above, never instead of it |

## A short line in phone apps

Where space is tight in an app on a phone or tablet, such as a map corner or
a bar fixed below a list, you may show this instead of the full line:

```
© OpenStreetMap contributors, Open Camping DB
```

All of these must hold:

- People see the short line without tapping, scrolling or looking for it.
- Tapping it opens a credits screen in the app, directly. The app's About or
  licences screen can be that screen.
- The credits screen shows the full attribution line and its two links, and
  says the data is under the Open Database License (ODbL) 1.0, linked to
  `https://opendatacommons.org/licenses/odbl/1-0/`.
- The credits screen also shows [NOTICE](../../NOTICE), or links to it at
  `https://github.com/opencampingdb/data/blob/main/NOTICE`. NOTICE holds the
  licences, the changes made and the disclaimers for G-NAF and the suburb
  boundaries, which the full line does not. An app that works offline should
  include the text.

A map people can move may fold the short line into an (i) button once it has
been shown for five seconds each time the map opens, if the button stays on
the map and opens the same credits screen. The line on a list does not fold.

A place page has room, and shows the address, so it shows the full line. So
do websites, and anything that can't be tapped, such as a share card, a
screenshot or a printed page.

The [licence page](licence.md#why-a-phone-app-may-show-a-short-line) explains
how this project reads the licences here.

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
