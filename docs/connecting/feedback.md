# Sending feedback

Apps send what their users report to the Open Camping DB intake. The
[feedback-engine](https://github.com/opencampingdb/feedback-engine)
repository holds the intake and a client SDK for JavaScript, TypeScript,
React Native and the web (`@opencampingdb/feedback`). Its
[integration guide](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md) is the full reference: what each submission
holds, how the client queues and retries, App Attest and Play Integrity, and
the release updater. The native packages,
[ocdb-swift](https://github.com/opencampingdb/ocdb-swift#send-feedback) and
[ocdb-kotlin](https://github.com/opencampingdb/ocdb-kotlin#send-feedback), do the
same in Swift and Kotlin, and are in beta.

The intake is at `https://ocdb-feedback-intake.scrytch.workers.dev`. Sending feedback needs an app key: open an
issue with the **App key** form in
[feedback-engine](https://github.com/opencampingdb/feedback-engine/issues/new/choose),
which is also the place to ask for help connecting your app. Reading
[recent places and changes](#recent-places-and-changes) needs no key, so you
can try the intake before you have one.

## Install the SDK

In JavaScript, TypeScript or React Native, install it from npm:

```sh
npm install @opencampingdb/feedback
```

Every release from 0.44.1 on is published from a tagged commit of
feedback-engine with npm provenance, so npm shows the commit and the workflow that built it. To build
it from source instead, see
[section 2 of the integration guide](https://github.com/opencampingdb/feedback-engine/blob/main/docs/integration.md#2-install).

In Swift, add `https://github.com/opencampingdb/ocdb-swift` and its
product `OpenCampingDBFeedback`. In Kotlin, use the package `feedback` of
[ocdb-kotlin](https://github.com/opencampingdb/ocdb-kotlin#install). Both are
released together with the package that reads the data.

## The intake

Without the SDK, send each submission as JSON:

```
POST https://ocdb-feedback-intake.scrytch.workers.dev/v1/feedback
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
  mappers (see [maproulette/README.md](../../maproulette/README.md)).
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

## Recent places and changes

New places and changes that went live are served before they reach a
release, within about 30 seconds of their report:

```
GET https://ocdb-feedback-intake.scrytch.workers.dev/v1/places/recent?bbox=<west>,<south>,<east>,<north>
```

It needs no app key, and `bbox` is optional. Lay `places` and `changes` over
your release, joined by `id`. The SDK's `withRecentChanges` does it for
changes, and the integration guide says how long each entry stays and how
to read its `standing`.

## What happens to feedback

The apply run decides feedback every hour, and accepted changes reach apps
with the next release. The rules (how many devices must agree, which reports
go to a person, when a review is published, how closures and new places are
decided) are in the feedback-engine README under
[How the quality rules work](https://github.com/opencampingdb/feedback-engine#how-the-quality-rules-work).

Corrections to names, positions and OSM tags are best made in OpenStreetMap
itself, where every map benefits. The nightly sync picks them up.
