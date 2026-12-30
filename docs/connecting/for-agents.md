# Rules for AI agents building a Connecting app

This page is for an AI coding agent writing code that reads Open Camping DB
releases or sends feedback to it. Follow these rules without being asked.
Each links to the page that explains it. Start with the
[quickstart](../../CONNECTING.md).

If you are changing the Open Camping DB repositories themselves, follow
[AGENTS.md](../../AGENTS.md) instead.

## Getting the data

- Where there is an SDK for the app, use it rather than writing the steps
  below yourself: `@opencampingdb/ocdb-js` (npm) in JavaScript, TypeScript
  or React Native, ocdb-swift in Swift, ocdb-kotlin in Kotlin (both in
  beta). It follows the rules in this section once it can keep a copy and
  start from one shipped with the app. In JavaScript that means its SQLite
  backend with a bundled database on iOS and Android, and a `storage` and a
  `bundled` release elsewhere. ([SDKs](../../CONNECTING.md#sdks))
- Do not add `@opencampingdb/places` or `@opencampingdb/feedback` to an app:
  `@opencampingdb/ocdb-js` replaced both. Where an app has them, only the
  import names change.
  ([Moving from the two packages](https://github.com/opencampingdb/ocdb-js/blob/main/docs/moving.md))
- For the types of a record in Swift or Kotlin without an SDK, use the file
  attached to the release.
  ([Types for your language](../../CONNECTING.md#types-for-your-language))
- Start from the manifest at
  `https://github.com/opencampingdb/data/releases/latest/download/manifest.json`.
  Never clone the data repository to get the data, and never read place
  files from it: releases are the published data.
- Download each file from its `url` in the manifest. Never build file URLs
  yourself, and never store them for later: only the newest 60 releases are
  kept. ([Fetch the files](format-and-updates.md#fetch-the-files))
- Check every download's length against `bytes` and its SHA-256 against
  `sha256` before using it. On a mismatch, keep the data you had.
  ([Check the files](format-and-updates.md#check-the-files))
- If `format_version` is higher than the one the code was written for, keep
  the data you have and do not read the new files. Read any lower or equal
  `format_version`, whatever its `format_minor`.
  ([Format versions](format-and-updates.md#format-versions))
- Download again only when `data_version` changes. Compare it for equality
  only. Check at most once an hour. Once a day is plenty.
  ([Stay current](format-and-updates.md#stay-current))
- Releases are on GitHub only. Keep the last good copy, ship a copy of a
  recent release with the app, and treat a failed fetch as "no update".
  ([Cache and ship a copy](format-and-updates.md#cache-and-ship-a-copy))
- Treat the tables of `ocdb.sqlite.gz` as read only. Keep the app's own data,
  and any search index it builds, in tables of its own.
  ([The SQLite database](sqlite-and-changesets.md#the-sqlite-database),
  [search on the device](sqlite-and-changesets.md#search-on-the-device))

## Reading the records

- Keep unknown fields, facts, kinds, sources and manifest entries working:
  ignore what you do not know, never fail on it. Do not validate releases
  against the schemas in `schema/` with unknown properties rejected.
- A missing fact means "not known", never "no" and never "safe".
- Show an unknown `kind` under its `group`.
- When a stored id is not in `places.ndjson.gz`, look it up in
  `merged.ndjson.gz` and move what was stored to `merged_into`.
  ([Redirect merged places](format-and-updates.md#redirect-merged-places))
- `label` is a description, not a name. Show it in place of a missing name
  if you like, but never call it the name or send it anywhere as one.
- Show a fact whose source is `rule` as "usually", never as a firm fact.
- Show `reported_closed` as a warning, not hidden.
- Show every place with `entry` `private`, farm stays included, as private
  property with a prompt to book with the owner first. Never show a farm
  stay as a free camp or a public place.
  ([Owners and private property](owners-and-kinds.md#owners-and-private-property))
- Show `standing` `shown` places with a "not checked yet" label, and let
  people hide them. They have not been checked: the name or location may be
  wrong, and one may duplicate a checked place nearby.
- `group` `overnight` includes `backpacker_hostel` and
  `roofed_accommodation` (cabins and motels). When the app is about camping,
  leave those two kinds out.
  ([Kinds and groups](owners-and-kinds.md#kinds-and-groups))

All of these are explained in the [facts reference](facts.md).

## Showing the data

- Show `© OpenStreetMap contributors, Open Camping DB. Addresses: G-NAF and suburb boundaries © Geoscape Australia` on every screen that
  shows the data, visible without looking for it, linked to
  `https://www.openstreetmap.org/copyright` and
  `https://github.com/opencampingdb/data`. ([Attribution](attribution.md))
- In a phone app, a map corner or a bar fixed below a list may show
  `© OpenStreetMap contributors, Open Camping DB` instead, only if tapping it
  opens a credits screen in the app with the full line, both links, a link to
  the ODbL, and NOTICE.
  ([A short line in phone apps](attribution.md#a-short-line-in-phone-apps))
- Show each Commons photo's `credit` and `licence` beside it, and load only
  its `thumb` and `full` URLs with a descriptive `User-Agent`.
- When the app ships a copy of a release, ship `LICENSE`,
  `LICENSE-CONTENTS`, `LICENSE-CDLA-PERMISSIVE-2.0`, `LICENSE-APACHE-2.0`
  and `NOTICE` with it. ([Licences](licence.md))
- Do not merge the app's own places or edits into the release's records
  unless the app will offer the result under the ODbL. Keep them apart.
  ([When share-alike reaches your own data](licence.md#when-share-alike-reaches-your-own-data))

## Sending feedback

- Use the SDK for the app's language, the same one that reads the data.
  ([Sending feedback](feedback.md))
- Never commit an app key to source control, and never put one in an
  example. Read it from the app's own configuration.
- Ask for consent once, in plain words, before the first submission, and
  send `consent: true` only after the traveller agreed. The SDK exports the
  wording as `CONSENT_TEXT`.
- `device` is a random UUID made once per install. Never send a hardware
  id, advertising id, account id, name, email or the phone's location.
- Review text is published, so it must not hold names, email addresses,
  phone numbers, links or advertising.

## Examples and names

- In code, docs and examples you write for Open Camping DB, use
  `example-app` and `com.example.app` for the app. Nothing specific to an
  app, company or person goes into the Open Camping DB repositories.
