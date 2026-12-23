"""Tests for pipeline.sync_gate: whether the nightly sync PR may merge itself."""

import json
import subprocess

import pytest

from pipeline.common import dump_record, place_path
from pipeline.sync_gate import MAX_KIND_CHANGES, check, main

ID = "ocdb_01M66ESC05ABAHDK00VT9VYQG6"
OTHER = "ocdb_01M66ESC05ABAHDK00VT9VYQG7"


def rec(place_id=ID, **over):
    base = {
        "id": place_id,
        "name": "Lakeside Caravan Park",
        "kind": "caravan_park",
        "group": "overnight",
        "location": {"lat": -36.5, "lon": 146.7},
        "osm": {"type": "node", "id": 10},
        "facts": {"fee": True, "toilets": True},
        "fact_sources": {"fee": "osm", "toilets": "osm"},
        "status": "open",
        "updated": "2026-10-01T00:00:00Z",
    }
    return {**base, **over}


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def base(repo):
    """repo as a git repository whose HEAD holds two records."""
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "octocat@users.noreply.github.com")
    git(repo, "config", "user.name", "octocat")
    # A machine whose global config signs commits would otherwise wait on its signer.
    git(repo, "config", "commit.gpgsign", "false")
    for r in (rec(), rec(OTHER, osm={"type": "node", "id": 11})):
        path = place_path(repo, r["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_record(r), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    return repo


def put(repo, r):
    place_path(repo, r["id"]).write_text(dump_record(r), encoding="utf-8")


def failed(result):
    return [c.name for c in result.checks if not c.passed]


def test_an_ordinary_osm_refresh_passes(base):
    put(base, rec(facts={"fee": False, "toilets": True}, name="Lakeside Holiday Park"))
    result = check(base, change_percent=0.5)
    assert result.passed, result.problems


def test_a_deleted_record_file_fails(base):
    place_path(base, OTHER).unlink()
    assert failed(check(base)) == ["No record file deleted"]


def test_a_travellers_value_changed_fails(base):
    put(base, rec(facts={"fee": True, "toilets": True, "power": True}, fact_sources={"fee": "osm", "toilets": "osm", "power": "feedback"}))
    git(base, "commit", "-qam", "feedback")
    put(base, rec(facts={"fee": True, "toilets": True, "power": False}, fact_sources={"fee": "osm", "toilets": "osm", "power": "osm"}))
    assert failed(check(base)) == ["Travellers', contributors' and owners' values kept"]


def test_an_owner_name_kept_through_a_merge_passes_and_lost_fails(base):
    put(base, rec(name="Owner Name", fact_sources={"fee": "osm", "toilets": "osm", "name": "owner"}))
    git(base, "commit", "-qam", "owner")
    put(base, {**rec(status="merged", merged_into=OTHER, name="Owner Name", fact_sources={"fee": "osm", "toilets": "osm", "name": "owner"})})
    put(base, rec(OTHER, osm={"type": "node", "id": 11}, name="Owner Name"))
    assert check(base).passed
    put(base, rec(OTHER, osm={"type": "node", "id": 11}, name="Something Else"))
    assert failed(check(base)) == ["Travellers', contributors' and owners' values kept"]


def test_status_closed_by_osm_passes_and_any_other_status_change_fails(base):
    put(base, rec(status="closed", fact_sources={"fee": "osm", "toilets": "osm", "status": "osm"}))
    assert check(base).passed
    put(base, rec(status="closed"))
    assert failed(check(base)) == ["Fields sync never sets left alone"]
    put(base, rec(rating={"average": 4}))
    assert failed(check(base)) == ["Fields sync never sets left alone"]


def test_too_many_kind_changes_fail(base):
    for n in range(MAX_KIND_CHANGES + 1):
        r = rec(f"ocdb_01M66ESC05ABAHDK00VT{n:04d}X", osm={"type": "node", "id": 100 + n})
        place_path(base, r["id"]).parent.mkdir(parents=True, exist_ok=True)
        put(base, r)
    git(base, "add", "-A")
    git(base, "commit", "-qm", "many")
    for n in range(MAX_KIND_CHANGES + 1):
        put(base, rec(f"ocdb_01M66ESC05ABAHDK00VT{n:04d}X", osm={"type": "node", "id": 100 + n}, kind="paid_campground"))
    assert failed(check(base)) == ["Kind changes"]


def test_a_far_move_is_counted_and_a_big_change_fails(base):
    put(base, rec(location={"lat": -36.6, "lon": 146.7}))
    result = check(base, change_percent=12.0)
    assert failed(result) == ["Records changed"]
    assert any(c.name.startswith("Records moved") and c.detail.startswith("1,") for c in result.checks)


def test_main_writes_the_verdict_and_appends_the_checks_to_the_report(base, tmp_path):
    put(base, rec(facts={"fee": False, "toilets": True}))
    summary, report, out = tmp_path / "s.json", tmp_path / "r.md", tmp_path / "g.json"
    summary.write_text(json.dumps({"change_percent": 0.3}))
    report.write_text("# OSM sync report\n")
    main(["--root", str(base), "--summary", str(summary), "--report", str(report), "--out", str(out)])
    assert json.loads(out.read_text())["auto_merge"] is True
    text = report.read_text()
    assert text.startswith("# OSM sync report\n\n## Merge checks") and "merges itself" in text


def test_a_protected_kind_or_description_lost_fails(base):
    put(base, rec(kind="paid_campground", description="By the lake", fact_sources={"fee": "osm", "toilets": "osm", "kind": "feedback", "description": "contributed"}))
    git(base, "commit", "-qam", "person")
    put(base, rec(kind="caravan_park", description="By the lake", fact_sources={"fee": "osm", "toilets": "osm", "kind": "feedback", "description": "contributed"}))
    assert failed(check(base)) == ["Travellers', contributors' and owners' values kept"]
    put(base, rec(status="merged", merged_into=OTHER, kind="paid_campground", description="By the lake", fact_sources={"fee": "osm", "toilets": "osm", "kind": "feedback", "description": "contributed"}))
    assert failed(check(base)) == ["Travellers', contributors' and owners' values kept"]


def test_too_many_merges_or_closes_fail(base):
    from pipeline.sync_gate import MAX_CLOSES

    ids = [f"ocdb_01M66ESC05ABAHDK00VT{n:04d}X" for n in range(MAX_CLOSES + 1)]
    for n, i in enumerate(ids):
        place_path(base, i).parent.mkdir(parents=True, exist_ok=True)
        put(base, rec(i, osm={"type": "node", "id": 100 + n}))
    git(base, "add", "-A")
    git(base, "commit", "-qm", "many")
    for n, i in enumerate(ids):
        put(base, rec(i, osm={"type": "node", "id": 100 + n}, status="closed", fact_sources={"fee": "osm", "toilets": "osm", "status": "osm"}))
    assert failed(check(base)) == ["Records closed because OSM marks them closed"]
    for n, i in enumerate(ids):
        put(base, rec(i, osm={"type": "node", "id": 100 + n}, status="merged", merged_into=OTHER))
    assert failed(check(base)) == ["Records merged into another"]


def test_a_merge_may_recompute_the_kept_records_rating(base):
    put(base, rec(status="merged", merged_into=OTHER))
    put(base, rec(OTHER, osm={"type": "node", "id": 11}, rating={"average": 4, "count": 1}))
    assert check(base).passed
    put(base, rec(status="closed", fact_sources={"fee": "osm", "toilets": "osm", "status": "osm"}))
    assert failed(check(base)) == ["Fields sync never sets left alone"]


def test_a_review_moved_by_a_merge_passes_and_a_lost_one_fails(base):
    reviews = base / "reviews"
    (reviews / f"{ID}.ndjson").write_text('{"id": "r1"}\n', encoding="utf-8")
    git(base, "add", "-A")
    git(base, "commit", "-qm", "review")
    (reviews / f"{ID}.ndjson").unlink()
    (reviews / f"{OTHER}.ndjson").write_text('{"id": "r1"}\n', encoding="utf-8")
    assert check(base).passed
    (reviews / f"{OTHER}.ndjson").unlink()
    assert failed(check(base)) == ["No review lost"]
