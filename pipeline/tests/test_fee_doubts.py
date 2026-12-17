"""Tests for fees that look wrong: free on a place whose name says it is a paid park."""

import pytest

from pipeline.kinds import fee_looks_wrong
from pipeline.sync import SyncResult, render_report
from pipeline.tests.test_fact_rules import place, write
from pipeline.validate import validate_repo

NOW = "2026-12-18T00:00:00Z"


def stay(name, fee=False, source="community_report", kind="caravan_park", **facts):
    return place(
        kind, group="overnight", name=name,
        facts={"fee": fee, **facts},
        sources={"fee": source, **{k: "osm" for k in facts}},
        dates={"fee": "2026-10-01T00:00:00Z"} if source != "osm" else None,
    )


@pytest.mark.parametrize("name", ["Lake Colac Caravan Park", "Proserpine Tourist Park", "Shoal Bay Holiday Park", "Kings Resort"])
def test_free_on_a_paid_park_name_looks_wrong(name):
    assert fee_looks_wrong(stay(name))


@pytest.mark.parametrize("record", [
    stay("Barbour Park Free Caravan Park"),
    stay("Lake Colac Caravan Park", fee=True),
    stay("Lake Colac Caravan Park", source="osm"),
    stay("Smiths Mill Campground", kind="campground"),
    place("dump_point", name="Warren Way Caravan Park", facts={"fee": False}, sources={"fee": "contributed"},
          dates={"fee": "2026-11-01T00:00:00Z"}),
])
def test_other_fees_are_left_alone(record):
    assert not fee_looks_wrong(record)


def test_a_park_chain_website_counts_as_a_paid_park():
    assert fee_looks_wrong(stay("Lakeside", kind="campground", website="https://www.big4.com.au/lakeside"))


def test_validation_refuses_a_free_community_report_on_a_paid_park(repo):
    write(repo, stay("Lake Colac Caravan Park"))
    errors = validate_repo(repo, now=NOW)
    assert any("paid park" in e for e in errors), errors


def test_validation_accepts_the_same_value_from_a_contributor(repo):
    write(repo, stay("Lake Colac Caravan Park", source="contributed"))
    assert not any("paid park" in e for e in validate_repo(repo, now=NOW))


def test_the_sync_report_lists_fees_that_look_wrong():
    record = stay("Lake Colac Caravan Park", source="contributed")
    report = render_report(SyncResult(fee_doubts=[record]))
    section = report.split("## Fees that look wrong", 1)[1].split("\n## ", 1)[0]
    assert "Lake Colac Caravan Park" in section
    assert "contributed" in section


def test_the_sync_report_says_none_when_no_fee_looks_wrong():
    report = render_report(SyncResult())
    section = report.split("## Fees that look wrong", 1)[1].split("\n## ", 1)[0]
    assert "None." in section
