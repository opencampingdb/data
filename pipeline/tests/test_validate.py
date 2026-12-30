"""Tests for pipeline.validate: schema and content checks over the repo."""

import json

import pytest
from jsonschema import Draft202012Validator

from pipeline import connecting
from pipeline.common import dump_line, dump_record, place_path
from pipeline.extract import extract_file
from pipeline.sync import sync
from pipeline.validate import validate_repo


@pytest.fixture
def synced(repo, v1_osm):
    sync(repo, extract_file(v1_osm), now="2026-10-01T16:00:00Z")
    return repo


def first_place(repo):
    path = sorted((repo / "places").rglob("*.json"))[0]
    return path, json.loads(path.read_text(encoding="utf-8"))


def write_place(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_record(rec), encoding="utf-8", newline="\n")


def make_review(place_id, **changes):
    review = {
        "id": "rev_01JBX0000000000000000000AA",
        "place": place_id,
        "stars": 4,
        "text": "Quiet spot by the creek, clean drop toilets.",
        "visited": "2026-09",
        "created": "2026-10-01T10:00:00Z",
        "app": "example-app",
        "contributor": "ctr_0123456789abcdef",
    }
    review.update(changes)
    return review


def write_review_lines(repo, place_id, lines):
    path = repo / "reviews" / f"{place_id}.ndjson"
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")
    return path


def write_review(repo, place_id, **changes):
    """One review, written in canonical form."""
    return write_review_lines(repo, place_id, [dump_line(make_review(place_id, **changes))])


def set_rating(repo, count, mean):
    path, rec = first_place(repo)
    rec["rating"] = {"count": count, "mean": mean}
    write_place(path, rec)
    return rec["id"]


def test_clean_repo_passes(synced):
    assert validate_repo(synced) == []


def test_valid_review_passes(synced):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id)
    assert validate_repo(synced) == []


def test_unknown_key_in_place_is_refused(synced):
    path, rec = first_place(synced)
    rec["owner"] = "someone"
    write_place(path, rec)
    assert any("owner" in e for e in validate_repo(synced))


def test_unknown_fact_is_refused(synced):
    path, rec = first_place(synced)
    rec["facts"]["hot_tub"] = True
    rec["fact_sources"]["hot_tub"] = "osm"
    write_place(path, rec)
    assert any("hot_tub" in e for e in validate_repo(synced))


def test_fact_without_source_is_refused(synced):
    path, rec = first_place(synced)
    key = next(iter(rec["facts"]))
    del rec["fact_sources"][key]
    write_place(path, rec)
    assert any("fact_sources" in e for e in validate_repo(synced))


def test_non_canonical_formatting_is_refused(synced):
    path, rec = first_place(synced)
    path.write_text(json.dumps(rec, indent=4), encoding="utf-8")
    assert any("canonical" in e for e in validate_repo(synced))


def test_too_many_decimal_places_is_refused(synced):
    path, rec = first_place(synced)
    rec["location"]["lat"] = -37.1234567
    write_place(path, rec)
    assert any("decimal" in e for e in validate_repo(synced))


def test_file_in_wrong_folder_is_refused(synced):
    path, rec = first_place(synced)
    wrong = synced / "places" / "__" / path.name
    wrong.parent.mkdir()
    path.rename(wrong)
    assert any("should be at" in e for e in validate_repo(synced))


def test_duplicate_osm_object_is_refused(synced):
    path, rec = first_place(synced)
    copy = dict(rec, id="ocdb_01JBX0000000000000000000ZZ")
    write_place(place_path(synced, copy["id"]), copy)
    assert any("same OSM object" in e for e in validate_repo(synced))


def test_review_for_unknown_place_is_refused(synced):
    write_review(synced, "ocdb_01JBX0000000000000000000ZZ")
    assert any("no such place" in e for e in validate_repo(synced))


def test_unknown_key_in_review_is_refused(synced):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, author="Sam")
    assert any("author" in e for e in validate_repo(synced))


@pytest.mark.parametrize(
    "text",
    [
        "Email me at sam.smith@example.com for directions",
        "Ring the ranger on 0412 345 678",
        "Ring the ranger on +61 3 5555 0000",
        "My name is Sam and we loved it",
        "Great spot. Cheers, Sam",
        "Follow @samcamps for more",
        "Details at https://example.org",
    ],
)
def test_personal_details_in_review_text_are_refused(synced, text):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, text=text)
    errors = validate_repo(synced)
    assert any("text" in e for e in errors), text


@pytest.mark.parametrize(
    "text",
    [
        "Sites 12 to 18 have 240V power, $25 a night in 2026.",
        "Drove in from Halls Gap, 4 km of gravel.",
    ],
)
def test_ordinary_review_text_passes(synced, text):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, text=text)
    assert validate_repo(synced) == []


def test_rating_must_match_reviews(synced):
    place_id = set_rating(synced, 2, 4.0)
    write_review(synced, place_id)
    assert any("rating" in e for e in validate_repo(synced))


def test_review_line_not_in_canonical_form_is_refused(synced):
    place_id = set_rating(synced, 1, 4.0)
    review = make_review(place_id)
    write_review_lines(synced, place_id, [json.dumps(review)])
    assert any("canonical" in e for e in validate_repo(synced))


def test_review_lines_must_be_sorted_by_id(synced):
    place_id = set_rating(synced, 2, 4.0)
    first = make_review(place_id, id="rev_01JBX0000000000000000000AB")
    second = make_review(place_id, id="rev_01JBX0000000000000000000AA")
    write_review_lines(synced, place_id, [dump_line(first), dump_line(second)])
    assert any("sorted by id" in e for e in validate_repo(synced))


def review_set(repo, stars_list, mean):
    place_id = set_rating(repo, len(stars_list), mean)
    lines = [
        dump_line(make_review(place_id, id=f"rev_01JBX00000000000000000000{n}", stars=stars))
        for n, stars in enumerate(stars_list)
    ]
    write_review_lines(repo, place_id, lines)


@pytest.mark.parametrize(
    "stars, mean",
    [
        ([4, 5], 4.5),
        ([4, 4, 5], 4.3),
        # 4.25 rounds half up to 4.3, where Python's round() would give 4.2.
        ([4, 4, 4, 5], 4.3),
        ([5, 5, 4], 4.7),
    ],
)
def test_rating_mean_rounded_half_up_passes(synced, stars, mean):
    review_set(synced, stars, mean)
    assert validate_repo(synced) == []


@pytest.mark.parametrize(
    "stars, mean",
    [
        ([4, 4, 5], 4.33),  # not rounded to 1 decimal place
        ([4, 4, 5], 4.35),  # close, but not the exact rounded value
        ([4, 4, 4, 5], 4.2),  # rounded half to even, not half up
    ],
)
def test_rating_mean_must_be_exact(synced, stars, mean):
    review_set(synced, stars, mean)
    assert any("rating" in e for e in validate_repo(synced))


def test_name_and_location_sources_are_allowed(synced):
    path, rec = first_place(synced)
    rec["fact_sources"]["name"] = "feedback"
    rec["fact_sources"]["location"] = "osm"
    rec["fact_dates"] = {"name": rec["updated"]}
    write_place(path, rec)
    assert validate_repo(synced) == []


def test_unknown_fact_source_key_is_refused(synced):
    path, rec = first_place(synced)
    rec["fact_sources"]["kind"] = "feedback"
    write_place(path, rec)
    assert any("kind" in e for e in validate_repo(synced))


def test_entry_fact_is_allowed(synced):
    path, rec = first_place(synced)
    rec["facts"]["entry"] = "customers"
    rec["fact_sources"]["entry"] = "osm"
    write_place(path, rec)
    assert validate_repo(synced) == []
    rec["facts"]["entry"] = "members"
    write_place(path, rec)
    assert any("entry" in e for e in validate_repo(synced))


def test_osm_amenity_facts_are_allowed(synced):
    path, rec = first_place(synced)
    new = {
        "fuels": ["diesel", "lpg"],
        "air": True,
        "hot_water": False,
        "toilet_type": "pit",
        "operator": "Lakeside Shire Council",
    }
    rec["facts"].update(new)
    rec["fact_sources"].update({key: "osm" for key in new})
    write_place(path, rec)
    assert validate_repo(synced) == []
    rec["facts"]["toilet_type"] = "outhouse"
    write_place(path, rec)
    assert any("toilet_type" in e for e in validate_repo(synced))
    rec["facts"]["toilet_type"] = "pit"
    rec["facts"]["fuels"] = ["kerosene"]
    write_place(path, rec)
    assert any("fuels" in e for e in validate_repo(synced))


@pytest.mark.parametrize(
    "text",
    [
        "Stayed 2026-10-30 to 2026-11-02, quiet all week.",
        "Visited 2026-10 and again 2026-11 2026-12.",
        "Arrived 2026-10-30T16:00:00Z and the gate was open.",
    ],
)
def test_iso_dates_in_review_text_are_not_phone_numbers(synced, text):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, text=text)
    assert validate_repo(synced) == []


def test_phone_number_next_to_a_date_is_still_refused(synced):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, text="On 2026-10-30 ring 0412 345 678 for the key")
    assert any("phone number" in e for e in validate_repo(synced))


def test_old_kind_is_refused(synced):
    path, rec = first_place(synced)
    rec["kind"] = "camp_site"
    write_place(path, rec)
    assert any("camp_site" in e for e in validate_repo(synced))


def test_group_must_match_kind(synced):
    path, rec = first_place(synced)
    rec["group"] = "emergency" if rec["group"] != "emergency" else "utility"
    write_place(path, rec)
    assert any("group" in e for e in validate_repo(synced))


def test_missing_group_is_refused(synced):
    path, rec = first_place(synced)
    del rec["group"]
    write_place(path, rec)
    assert any("group" in e for e in validate_repo(synced))


def test_water_type_fact(synced):
    path, rec = first_place(synced)
    rec["facts"]["water_type"] = "tank_fill"
    rec["fact_sources"]["water_type"] = "osm"
    write_place(path, rec)
    assert validate_repo(synced) == []
    rec["facts"]["water_type"] = "bore"
    write_place(path, rec)
    assert any("water_type" in e for e in validate_repo(synced))


def test_nearby_facts_from_osm_are_allowed(synced):
    path, rec = first_place(synced)
    new = {
        "nearest_beach": {"distance_m": 320, "name": "Fixture Main Beach"},
        "nearest_boat_ramp": {"distance_m": 3000},
        "nearest_major_road": {"distance_m": 140, "name": "Example Highway"},
        "entrances": [{"lat": -30.001, "lon": 149.9998, "source": "road_join", "osm_node": 210}],
        "locality": {"name": "Example Town", "osm_id": 101, "type": "town", "distance_m": 12340},
        "lga": {"name": "Example Shire", "osm_id": 202},
        "protected_area": {"name": "Example National Park", "osm_id": 303, "osm_type": "relation"},
        "nearest_waterway": {"name": "Example Creek", "osm_id": 404, "distance_m": 90},
        "nearest_feature": {"name": "Example Hill", "type": "peak", "osm_id": 505, "osm_type": "node", "distance_m": 220},
        "pub": True,
        "fuel": True,
        "car_wash": True,
    }
    rec["facts"].update(new)
    rec["fact_sources"].update({key: "osm" for key in new})
    write_place(path, rec)
    assert validate_repo(synced) == []
    rec["facts"]["nearest_boat_ramp"] = {"distance_m": 5010}
    write_place(path, rec)
    assert any("nearest_boat_ramp" in e for e in validate_repo(synced))
    rec["facts"]["nearest_boat_ramp"] = {"distance_m": 3000}
    rec["facts"]["nearest_major_road"] = {"distance_m": 510}
    write_place(path, rec)
    assert any("nearest_major_road" in e for e in validate_repo(synced))
    rec["facts"]["nearest_major_road"] = {"distance_m": 140}
    rec["facts"]["locality"] = {"name": "Example Town", "osm_id": 101, "type": "suburb", "distance_m": 12340}
    write_place(path, rec)
    assert any("locality" in e for e in validate_repo(synced))
    rec["facts"]["locality"] = {"name": "Example Town", "osm_id": 101, "type": "town", "distance_m": 12340}
    rec["facts"]["nearest_waterway"] = {"name": "Example Creek", "osm_id": 404, "distance_m": 210}
    write_place(path, rec)
    assert any("nearest_waterway" in e for e in validate_repo(synced))
    rec["facts"]["nearest_waterway"] = {"name": "Example Creek", "osm_id": 404, "distance_m": 90}
    rec["facts"]["nearest_feature"] = {"name": "Example Hill", "type": "suburb", "osm_id": 505, "osm_type": "node", "distance_m": 220}
    write_place(path, rec)
    assert any("nearest_feature" in e for e in validate_repo(synced))


@pytest.mark.parametrize("fact, value", [
    ("nearest_beach", {"distance_m": 200}),
    ("nearest_boat_ramp", {"distance_m": 200}),
    ("nearest_major_road", {"distance_m": 200}),
    ("entrances", [{"lat": -30.001, "lon": 149.9998, "source": "road_join", "osm_node": 210}]),
    ("locality", {"name": "Example Town", "osm_id": 101, "type": "town", "distance_m": 200}),
    ("lga", {"name": "Example Shire", "osm_id": 202}),
    ("protected_area", {"name": "Example National Park", "osm_id": 303, "osm_type": "relation"}),
    ("nearest_waterway", {"name": "Example Creek", "osm_id": 404, "distance_m": 90}),
    ("nearest_feature", {"name": "Example Hill", "type": "peak", "osm_id": 505, "osm_type": "node", "distance_m": 220}),
])
def test_reported_nearby_fact_is_refused(synced, fact, value):
    path, rec = first_place(synced)
    rec["facts"][fact] = value
    rec["fact_sources"][fact] = "feedback"
    rec["fact_dates"] = {fact: rec["updated"]}
    write_place(path, rec)
    errors = validate_repo(synced)
    assert any(fact in e and "osm" in e for e in errors), errors


def test_contributed_place_without_osm_link_is_valid(synced):
    rec = {
        "id": "ocdb_01JBX0000000000000000000C1",
        "name": "Contributed Camp",
        "kind": "free_camp",
        "group": "overnight",
        "location": {"lat": -30.0, "lon": 140.0},
        "osm": None,
        "facts": {},
        "status": "open",
        "rating": None,
        "fact_sources": {"name": "contributed", "location": "contributed"},
        "fact_dates": {"name": "2026-10-01T16:00:00Z", "location": "2026-10-01T16:00:00Z"},
        "updated": "2026-10-01T16:00:00Z",
    }
    write_place(place_path(synced, rec["id"]), rec)
    assert validate_repo(synced) == []


def test_contributed_status_source_is_valid(synced):
    path, rec = first_place(synced)
    rec["status"] = "closed"
    rec["fact_sources"]["status"] = "contributed"
    rec["fact_dates"] = {"status": rec["updated"]}
    write_place(path, rec)
    assert validate_repo(synced) == []


def test_unknown_source_value_is_refused(synced):
    path, rec = first_place(synced)
    rec["fact_sources"]["name"] = "scraped"
    write_place(path, rec)
    assert any("scraped" in e for e in validate_repo(synced))


def test_value_not_from_osm_needs_a_date(synced):
    path, rec = first_place(synced)
    rec["fact_sources"]["name"] = "feedback"
    write_place(path, rec)
    assert any("fact_dates" in e for e in validate_repo(synced))


def test_date_for_an_osm_value_is_refused(synced):
    path, rec = first_place(synced)
    key = next(iter(rec["facts"]))
    rec["fact_dates"] = {key: rec["updated"]}
    write_place(path, rec)
    assert any("fact_dates" in e for e in validate_repo(synced))


def test_fact_date_after_updated_is_refused(synced):
    path, rec = first_place(synced)
    rec["fact_sources"]["status"] = "contributed"
    rec["fact_dates"] = {"status": "2099-01-01T00:00:00Z"}
    write_place(path, rec)
    assert any("later than updated" in e for e in validate_repo(synced))


def test_osm_timestamp_must_be_utc_seconds(synced):
    path, rec = first_place(synced)
    rec["osm"]["timestamp"] = "2024-05-06 07:08"
    write_place(path, rec)
    assert any("timestamp" in e for e in validate_repo(synced))


def test_last_confirmed_may_be_later_than_updated(synced):
    path, rec = first_place(synced)
    rec["last_confirmed"] = "2026-10-20T03:00:00Z"
    write_place(path, rec)
    assert validate_repo(synced, now="2026-10-21T00:00:00Z") == []


def test_last_confirmed_in_the_future_is_refused(synced):
    path, rec = first_place(synced)
    rec["last_confirmed"] = "2026-10-22T00:00:00Z"
    write_place(path, rec)
    assert any("last_confirmed" in e for e in validate_repo(synced, now="2026-10-21T00:00:00Z"))


def test_last_confirmed_must_be_utc_seconds(synced):
    path, rec = first_place(synced)
    rec["last_confirmed"] = "2026-10-20"
    write_place(path, rec)
    assert any("last_confirmed" in e for e in validate_repo(synced, now="2026-10-21T00:00:00Z"))


def write_blocked(repo, contributors, text=None):
    path = repo / "moderation" / "blocked_contributors.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"contributors": [{"contributor": c, "added": "2026-11-02", "reason": "spam_ad"} for c in contributors]}
    path.write_text(text if text is not None else dump_record(body), encoding="utf-8", newline="\n")


def test_review_needs_a_contributor(synced):
    place_id = set_rating(synced, 1, 4.0)
    review = make_review(place_id)
    del review["contributor"]
    write_review_lines(synced, place_id, [dump_line(review)])
    assert any("contributor" in e for e in validate_repo(synced))


def test_visited_nearby_is_only_true(synced):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, visited_nearby=True)
    assert validate_repo(synced) == []
    write_review(synced, place_id, visited_nearby=False)
    assert validate_repo(synced) != []


def test_hidden_review_is_left_out_of_the_rating(synced):
    place_id = set_rating(synced, 1, 5.0)
    shown = make_review(place_id, id="rev_01JBX0000000000000000000AA", stars=5)
    hidden = make_review(place_id, id="rev_01JBX0000000000000000000AB", stars=1, hidden="reported")
    write_review_lines(synced, place_id, [dump_line(shown), dump_line(hidden)])
    assert validate_repo(synced) == []


def test_only_hidden_reviews_means_no_rating(synced):
    path, rec = first_place(synced)
    write_review(synced, rec["id"], hidden="moderator")
    assert validate_repo(synced) == []
    set_rating(synced, 1, 4.0)
    assert any("no visible reviews" in e for e in validate_repo(synced))


def test_unknown_hidden_value_is_refused(synced):
    place_id = set_rating(synced, 1, 4.0)
    write_review(synced, place_id, hidden="spam")
    assert validate_repo(synced) != []


def test_blocked_contributor_is_left_out_of_the_rating(synced):
    place_id = set_rating(synced, 1, 5.0)
    shown = make_review(place_id, id="rev_01JBX0000000000000000000AA", stars=5)
    blocked = make_review(place_id, id="rev_01JBX0000000000000000000AB", stars=1, contributor="ctr_ffffffffffffffff")
    write_review_lines(synced, place_id, [dump_line(shown), dump_line(blocked)])
    write_blocked(synced, ["ctr_ffffffffffffffff"])
    assert validate_repo(synced) == []


def test_blocked_list_must_be_sorted_and_unique(synced):
    write_blocked(synced, ["ctr_ffffffffffffffff", "ctr_0000000000000000"])
    assert any("sorted" in e for e in validate_repo(synced))
    write_blocked(synced, ["ctr_0000000000000000", "ctr_0000000000000000"])
    assert validate_repo(synced) != []


def test_blocked_list_must_match_its_schema(synced):
    write_blocked(synced, [], text='{\n  "contributors": [\n    {\n      "contributor": "Sam"\n    }\n  ]\n}\n')
    assert any("blocked_contributors" in e for e in validate_repo(synced))


def test_unexpected_file_in_moderation_is_refused(synced):
    (synced / "moderation").mkdir()
    (synced / "moderation" / "notes.txt").write_text("x", encoding="utf-8")
    assert any("unexpected file in moderation" in e for e in validate_repo(synced))


# ---------------------------------------------------------------- fees


def test_a_fees_folder_is_refused(synced):
    (synced / "fees").mkdir()
    (synced / "fees" / "ocdb_01JBX00000000000000000ZZZZ.ndjson").write_text("{}\n", encoding="utf-8")
    assert any(e.startswith("fees/: fee reports are no longer collected") for e in validate_repo(synced))


def new_place(**changes):
    """A place a traveller added, as the feedback engine writes it."""
    rec = {
        "id": "ocdb_01JC0000000000000000000009",
        "name": None,
        "kind": "free_camp",
        "group": "overnight",
        "location": {"lat": -35.1, "lon": 149.2},
        "osm": None,
        "facts": {},
        "status": "open",
        "rating": None,
        "standing": "shown",
        "fact_sources": {"location": "feedback"},
        "fact_dates": {"location": "2026-10-30T01:00:00Z"},
        "updated": "2026-10-30T01:00:00Z",
    }
    rec.update(changes)
    return rec


@pytest.mark.parametrize("standing", ["shown", "confirmed", "held", "hidden"])
def test_a_new_place_carries_its_standing(synced, standing):
    rec = new_place(standing=standing)
    write_place(place_path(synced, rec["id"]), rec)
    assert validate_repo(synced, now="2026-10-31T00:00:00Z") == []


def test_standing_must_be_a_known_value(synced):
    rec = new_place(standing="withdrawn")
    write_place(place_path(synced, rec["id"]), rec)
    assert any("standing" in e for e in validate_repo(synced, now="2026-10-31T00:00:00Z"))


@pytest.mark.parametrize("action", ["restore", "hide"])
def test_a_new_place_carries_a_moderator_decision(synced, action):
    rec = new_place(moderator={"action": action, "at": "2026-10-30T02:00:00Z"})
    write_place(place_path(synced, rec["id"]), rec)
    assert validate_repo(synced, now="2026-10-31T00:00:00Z") == []


def test_a_moderator_decision_must_be_restore_or_hide(synced):
    rec = new_place(moderator={"action": "delete", "at": "2026-10-30T02:00:00Z"})
    write_place(place_path(synced, rec["id"]), rec)
    assert any("moderator" in e or "delete" in e for e in validate_repo(synced, now="2026-10-31T00:00:00Z"))


def test_only_a_place_a_traveller_added_has_a_moderator_decision(synced):
    path, rec = first_place(synced)
    rec["moderator"] = {"action": "hide", "at": "2026-10-30T02:00:00Z"}
    write_place(path, rec)
    assert any("moderator" in e for e in validate_repo(synced))


def test_only_a_place_a_traveller_added_has_a_standing(synced):
    path, rec = first_place(synced)
    rec["standing"] = "shown"
    write_place(path, rec)
    assert any("standing" in e for e in validate_repo(synced))


def test_charges_from_osm_pass_in_or_out_of_spec_with_check_dates(synced):
    path, rec = first_place(synced)
    rec["facts"].update({"charge": "$12", "charge_conditional": "75 AUD/night @ (Dec-Jan)"})
    rec["fact_sources"].update({"charge": "osm", "charge_conditional": "osm"})
    rec["osm"]["check_dates"] = {"charge": "2026-11-03"}
    write_place(path, rec)
    assert validate_repo(synced) == []
    rec["osm"]["check_dates"] = {"charge_powered": "2026-11-03"}
    write_place(path, rec)
    assert validate_repo(synced) != []


# The served schemas and the Connecting-app place schema (pipeline.connecting).


def schema_nodes(node):
    """Every dict in a schema, depth first."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from schema_nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from schema_nodes(value)


def connecting_validator():
    schema = connecting.connecting_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def strict_validator():
    return Draft202012Validator(connecting.load_schema(connecting.STRICT_PLACE_SCHEMA))


def test_every_schema_id_is_its_served_url():
    assert "place.schema.json" in connecting.SCHEMA_FILES
    for name in connecting.SCHEMA_FILES:
        assert connecting.load_schema(name)["$id"] == "https://opencampingdb.github.io/schema/" + name
    assert connecting.connecting_schema()["$id"] == (
        "https://opencampingdb.github.io/schema/place.connecting.schema.json"
    )


def test_connecting_schema_allows_unknown_properties_at_every_object_level():
    strict = connecting.load_schema(connecting.STRICT_PLACE_SCHEMA)
    closed = [node for node in schema_nodes(strict) if node.get("additionalProperties") is False]
    assert len(closed) > 10
    assert not [
        node for node in schema_nodes(connecting.connecting_schema())
        if node.get("additionalProperties") is False
    ]


def test_connecting_schema_is_made_from_the_strict_one():
    strict = connecting.load_schema(connecting.STRICT_PLACE_SCHEMA)
    strict["properties"]["facts"]["properties"]["new_fact"] = {"type": "boolean"}
    made = connecting.connecting_schema(strict)
    assert made["properties"]["facts"]["properties"]["new_fact"] == {"type": "boolean"}
    assert made["required"] == strict["required"]
    # The strict schema it was made from is left as it was.
    assert strict["additionalProperties"] is False


def test_connecting_schema_accepts_unknown_fields_the_strict_one_refuses(synced):
    _, rec = first_place(synced)
    assert not list(strict_validator().iter_errors(rec))
    rec["new_field"] = {"anything": [1, 2]}
    rec["facts"]["new_fact"] = "yes"
    rec["fact_sources"]["new_fact"] = "osm"
    rec["location"]["accuracy_m"] = 5
    rec["kind"] = "glamping_site"
    rec["facts"]["toilets"] = True
    rec["fact_sources"]["toilets"] = "rule"
    rec["fact_rules"] = {"toilets": "kind:glamping_site"}
    assert not list(connecting_validator().iter_errors(rec))
    assert list(strict_validator().iter_errors(rec))


def test_connecting_schema_accepts_values_a_minor_format_may_add(synced):
    _, rec = first_place(synced)
    rec["facts"].update(power=True, vehicle_access="buses_only")
    rec["fact_sources"].update(power="a_new_source", vehicle_access="osm")
    assert not list(connecting_validator().iter_errors(rec))
    assert list(strict_validator().iter_errors(rec))

    made = connecting.connecting_schema()["properties"]
    strict = connecting.load_schema(connecting.STRICT_PLACE_SCHEMA)["properties"]
    sources = next(iter(strict["fact_sources"]["patternProperties"].values()))["enum"]
    assert made["fact_sources"]["additionalProperties"]["x-ocdb-known-sources"] == sources
    known = strict["facts"]["properties"]["vehicle_access"]["enum"]
    assert made["facts"]["properties"]["vehicle_access"]["x-ocdb-known-values"] == known


def test_connecting_schema_still_checks_the_fields_it_knows(synced):
    _, rec = first_place(synced)
    for change in (
        lambda r: r["location"].update(lat="north"),
        lambda r: r.pop("id"),
        lambda r: r["facts"].update(power="yes"),
        lambda r: r["fact_sources"].update(new_fact=""),
        lambda r: r["fact_sources"].update(power=1),
        lambda r: r.update(group="somewhere"),
        lambda r: r.update(kind=""),
    ):
        changed = json.loads(json.dumps(rec))
        change(changed)
        assert list(connecting_validator().iter_errors(changed)), change
