"""Tests for a place to stay that the release closes by a documented name rule (schema/fact_rules.json)."""

import json

import pytest
from jsonschema import Draft202012Validator

from pipeline.common import SCHEMA_DIR, with_rule_status
from pipeline.release import closed_by_rule
from pipeline.tests.test_fact_rules import place, released, write


def stay(name, kind="campground", **changes):
    return place(kind, group="overnight", name=name, **changes)


@pytest.mark.parametrize("name,rule", [
    ("Exchange Hotel Caravan Park - CLOSED", "name:closed"),
    ("Hoddywell Caravan Park - Closed for Renov", "name:closed"),
    ("Former Seaspray Caravan Park", "name:closed"),
    ("Yates Crossing - Crown Land - Camping Prohibited", "name:no_camping"),
    ("Beardmore Stock Reserve Only NO CAMPING", "name:no_camping"),
    ("Grand Canyon Happy Campers Office", "name:office"),
    ("OP Camping (Organisers and Performers)", "name:event_only"),
    ("Stallholders' Camping (Grand Canyon)", "name:event_only"),
    ("Volunteer Camping Cloudland", "name:event_only"),
    ("Temporary Camping Only - Country Music Festival", "name:event_only"),
])
def test_a_place_to_stay_whose_name_says_so_is_released_closed(repo, tmp_path, name, rule):
    write(repo, stay(name))
    [record] = released(repo, tmp_path)
    assert record["status"] == "closed"
    assert record["fact_sources"]["status"] == "rule"
    assert record["fact_rules"]["status"] == rule


@pytest.mark.parametrize("name", [
    "Smiths Mill Campground",
    "No camping fees at this reserve",
    "Enclosed Bay Camp",
    "Volunteer Point Campground",
])
def test_an_ordinary_name_stays_open(repo, tmp_path, name):
    write(repo, stay(name))
    [record] = released(repo, tmp_path)
    assert record["status"] == "open"
    assert "status" not in record["fact_sources"]
    assert "status" not in record.get("fact_rules", {})


def test_a_place_that_is_not_a_place_to_stay_is_left_alone(repo, tmp_path):
    write(repo, place("dump_point", name="Former Caravan Park Dump Point"))
    [record] = released(repo, tmp_path)
    assert record["status"] == "open"
    assert "status" not in record["fact_sources"]


def test_a_roofed_place_named_office_is_left_alone(repo, tmp_path):
    write(repo, stay("Pender Lea Post Office", kind="roofed_accommodation"))
    [record] = released(repo, tmp_path)
    assert record["status"] == "open"


def test_a_roofed_place_named_closed_is_closed(repo, tmp_path):
    write(repo, stay("Wangaratta Family Motel (Closed)", kind="roofed_accommodation"))
    [record] = released(repo, tmp_path)
    assert record["status"] == "closed"


def test_a_status_someone_set_wins_over_the_rule(repo, tmp_path):
    record = stay("Thomson River Caravan Park (Closed)", sources={"status": "feedback"},
                  fact_dates={"status": "2026-12-01T00:00:00Z"})
    write(repo, record)
    [out] = released(repo, tmp_path)
    assert out["status"] == "open"
    assert out["fact_sources"]["status"] == "feedback"
    assert "status" not in out.get("fact_rules", {})


def test_a_place_already_closed_keeps_its_own_status(repo, tmp_path):
    write(repo, stay("Burrellea Caravan Park - Closed", status="closed", sources={"status": "osm"}))
    [out] = released(repo, tmp_path)
    assert out["status"] == "closed"
    assert out["fact_sources"]["status"] == "osm"


def test_the_rule_never_changes_the_stored_record():
    record = stay("Exchange Hotel Caravan Park - CLOSED")
    before = repr(record)
    out = with_rule_status(record)
    assert repr(record) == before
    assert out["status"] == "closed"
    assert with_rule_status(out) == out


def test_a_renamed_place_is_released_open_again(repo, tmp_path):
    record = stay("Exchange Hotel Caravan Park - CLOSED")
    write(repo, record)
    [first] = released(repo, tmp_path)
    write(repo, dict(record, name="Exchange Hotel Caravan Park"))
    [second] = released(repo, tmp_path / "again")
    assert (first["status"], second["status"]) == ("closed", "open")
    assert "status" not in second["fact_sources"]


def test_a_place_with_no_name_is_left_alone():
    record = stay(None)
    assert with_rule_status(record) is record


def test_a_place_closed_by_rule_matches_the_schema(repo, tmp_path):
    write(repo, stay("Exchange Hotel Caravan Park - CLOSED"))
    [record] = released(repo, tmp_path)
    schema = json.loads((SCHEMA_DIR / "place.schema.json").read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(record)) == []


def test_the_release_lists_the_places_it_closes(repo):
    write(repo, stay("Exchange Hotel Caravan Park - CLOSED"))
    assert [r["name"] for r in closed_by_rule(repo)] == ["Exchange Hotel Caravan Park - CLOSED"]
