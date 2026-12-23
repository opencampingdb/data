"""Tests for kinds a person confirmed from a place's own website (moderation/confirmed_kinds.json)."""

import json

from pipeline.common import dump_record, place_path
from pipeline.confirmed_kinds import apply_confirmed
from pipeline.sync import SyncResult, render_report
from pipeline.tests.test_fact_rules import place, write
from pipeline.validate import validate_repo

NOW = "2026-12-18T00:00:00Z"
OTHER_ID = "ocdb_01M66CKP2X55A8CVGR95ZFJ171"


def camp(kind="campground", **changes):
    return place(kind, group="overnight", name="Manbulloo Homestead", **changes)


def entry(place_id, kind="farm_stay", **changes):
    return {
        "id": place_id, "kind": kind, "added": "2026-12-18", "reviewer": "a person",
        "evidence": "https://example.com/our-farm-camping", **changes,
    }


def write_list(repo, *entries):
    path = repo / "moderation" / "confirmed_kinds.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(dump_record({"places": list(entries)}), encoding="utf-8", newline="\n")


def stored(repo, place_id):
    return json.loads(place_path(repo, place_id).read_text(encoding="utf-8"))


def test_a_confirmed_farm_stay_gets_its_kind_as_a_contribution(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"]))
    changed = apply_confirmed(repo, now=NOW)
    after = stored(repo, record["id"])
    assert [r["id"] for r in changed] == [record["id"]]
    assert (after["kind"], after["group"]) == ("farm_stay", "overnight")
    assert after["fact_sources"]["kind"] == "contributed"
    assert after["fact_dates"]["kind"] == "2026-12-18T00:00:00Z"
    assert after["updated"] == NOW
    assert validate_repo(repo, now=NOW) == []


def test_a_not_a_farm_stay_entry_sets_the_kind_a_person_chose(repo):
    record = camp(kind="farm_stay")
    write(repo, record)
    write_list(repo, entry(record["id"], kind="caravan_park"))
    apply_confirmed(repo, now=NOW)
    assert stored(repo, record["id"])["kind"] == "caravan_park"


def test_the_owners_kind_wins(repo):
    record = camp(kind="caravan_park", sources={"kind": "owner"}, dates={"kind": "2026-10-01T00:00:00Z"}, owner_verified=True)
    write(repo, record)
    write_list(repo, entry(record["id"]))
    assert apply_confirmed(repo, now=NOW) == []
    assert stored(repo, record["id"])["kind"] == "caravan_park"
    assert validate_repo(repo, now=NOW) == []


def test_applying_twice_changes_nothing(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"]))
    apply_confirmed(repo, now=NOW)
    before = stored(repo, record["id"])
    assert apply_confirmed(repo, now="2026-12-19T00:00:00Z") == []
    assert stored(repo, record["id"]) == before


def test_a_merged_place_drops_out(repo):
    record = camp(status="merged", merged_into=OTHER_ID)
    write(repo, record)
    write(repo, camp(id=OTHER_ID, osm={"type": "node", "id": 316599211, "version": 1}))
    write_list(repo, entry(record["id"]))
    assert apply_confirmed(repo, now=NOW) == []
    assert not any("confirmed_kinds" in e for e in validate_repo(repo, now=NOW))


def test_validation_finds_an_entry_not_yet_applied(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"]))
    errors = validate_repo(repo, now=NOW)
    assert any("confirmed_kinds" in e and "apply" in e for e in errors), errors


def test_validation_refuses_an_unknown_place_and_a_kind_that_is_not_a_place_to_stay(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(OTHER_ID), entry(record["id"], kind="dump_point"))
    errors = [e for e in validate_repo(repo, now=NOW) if "confirmed_kinds" in e]
    assert any(OTHER_ID in e and "not a place" in e for e in errors), errors
    assert any("place to stay" in e for e in errors), errors


def test_validation_needs_an_evidence_link(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"], evidence="our website"))
    assert any("confirmed_kinds" in e for e in validate_repo(repo, now=NOW))


def test_the_sync_report_lists_kinds_that_changed():
    record = camp(kind="farm_stay")
    report = render_report(SyncResult(kind_changes=[{"record": record, "from": "campground"}]))
    section = report.split("## Kinds changed", 1)[1].split("\n## ", 1)[0]
    assert "Manbulloo Homestead" in section and "campground" in section and "farm_stay" in section
    assert "None." in render_report(SyncResult()).split("## Kinds changed", 1)[1].split("\n## ", 1)[0]


def test_a_travellers_later_kind_wins_and_validation_still_passes(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"], added="2026-11-01"))
    apply_confirmed(repo, now=NOW)
    after = stored(repo, record["id"])
    after.update(kind="caravan_park", updated=NOW)
    after["fact_sources"]["kind"] = "feedback"
    after["fact_dates"]["kind"] = "2026-12-10T00:00:00Z"
    write(repo, after)
    assert apply_confirmed(repo, now=NOW) == []
    assert stored(repo, record["id"])["kind"] == "caravan_park"
    assert validate_repo(repo, now=NOW) == []


def test_an_evidence_link_must_name_a_site(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"], evidence="https://"))
    assert any("confirmed_kinds" in e for e in validate_repo(repo, now=NOW))


def test_a_check_dated_after_today_utc_is_refused_and_not_written(repo):
    # 18 Dec in Australia while it is still 17 Dec in UTC: date it 17 Dec.
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"], added="2026-12-18"))
    assert apply_confirmed(repo, now="2026-12-17T21:00:00Z") == []
    assert any("after today" in e for e in validate_repo(repo, now="2026-12-17T21:00:00Z"))


def test_validation_checks_the_date_without_a_given_now(repo):
    record = camp()
    write(repo, record)
    write_list(repo, entry(record["id"], added="2099-01-01"))
    assert any("after today" in e for e in validate_repo(repo))
