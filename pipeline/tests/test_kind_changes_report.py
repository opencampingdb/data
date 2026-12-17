"""The sync report's "Kinds changed" list for records that follow a merged OSM object."""

from pipeline.tests.test_custody import (
    DELETED_INTO_WAY_20,
    LAT,
    PARK,
    T2,
    T3,
    FakeOsm,
    M,
    first_sync,
    history,
    obj,
    record_of,
    sync,
    version,
)


def merge_run(repo, way_kind=None):
    ids = first_sync(repo, obj("way", 20, "Lakeside Caravan Park", lat=LAT + 900 * M))
    older = ids[("way", 20)]
    sync(
        repo,
        [obj("way", 20, "Lakeside Caravan Park", lat=LAT + 900 * M), obj("node", 10, "Lakeside Caravan Park", kind="paid_campground")],
        now=T2,
    )
    fake = FakeOsm()
    fake.node(10, [version(1, 100, PARK), version(2, 705, visible=False)])
    fake.changeset(705, DELETED_INTO_WAY_20.replace('<node id="11" version="2"/>', ""))
    extra = {"kind": way_kind} if way_kind else {}
    way = obj("way", 20, "Lakeside Caravan Park", lat=LAT + 900 * M, version=2, **extra)
    return older, sync(repo, [way], now=T3, history=history(repo, fake))


def test_a_merge_into_an_older_record_is_not_a_kind_change(repo):
    older, result = merge_run(repo)
    assert record_of(repo, older)["kind"] == "caravan_park"
    assert result.kind_changes == []


def test_a_kept_older_record_whose_kind_changes_is_listed_once(repo):
    older, result = merge_run(repo, way_kind="free_camp")
    assert [(c["record"]["id"], c["from"], c["record"]["kind"]) for c in result.kind_changes] == [(older, "caravan_park", "free_camp")]
