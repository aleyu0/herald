"""Check the campus calendar import against a saved sample of its API response."""

import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
import official
import server
from test_privacy import api, auth, fake, save, scan  # noqa: F401 (fixtures)

SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "ucsd_events.json").read_text())
NOW = datetime(2026, 12, 19, 6, 0, tzinfo=official.PACIFIC_TZ)

HIKE = "50704496553149:54656841763416"
SWIM = "54232262323001:54232262323002"
OPEN_HOUSE = "54790952839104:54790974129214"
BASKETBALL = "54243449394243:54243449394244"


@pytest.fixture
def feed(fake, monkeypatch):
    """The events the calendar returns. Tests edit this list to change the feed."""
    events = [copy.deepcopy(e["event"]) for e in SAMPLE["events"]]
    monkeypatch.setattr(official, "fetch_feed", lambda: copy.deepcopy(events))
    return events


def run(): return official.import_official_events(NOW)


def stored(fake): return {r["external_id"]: r for r in fake.tables.get("events", []) if r.get("external_id") and not r.get("deleted_at")}


def find(feed, external_id): return next(e for e in feed if str(e["id"]) == external_id.split(":")[0])


def test_maps_fields(fake, feed):
    assert run() == {"added": 7, "updated": 0, "removed": 0, "skipped": 2}
    source = find(feed, SWIM)
    row = stored(fake)[SWIM]
    assert row["title"] == source["title"].strip()
    assert (row["date_resolved"], row["time_start"], row["time_end"]) == ("2026-12-19", "11:00", "13:00")
    assert row["date_text"] == "Saturday, December 19, 2026"
    assert (row["location_name"], row["location_detail"]) == ("Canyonview Aquatic Center", None)
    assert row["description"] == source["description_text"].strip()
    assert row["organizer"] == "Athletics"
    assert row["url"] == source["localist_url"]
    assert row["image_path"] == source["photo_url"]
    assert (row["source"], row["is_official"], row["is_public"]) == ("ucsd", True, True)
    assert row["user_id"] == official.SYSTEM_USER_ID
    assert len([k for k in stored(fake) if k.startswith(OPEN_HOUSE.split(":")[0])]) == 3  # one row per day


def test_maps_room_several_groups_and_missing_values(feed):
    event = find(feed, SWIM)
    instance = event["event_instances"][0]["event_instance"]
    event.update(room_number=" 101 ", groups=[{"name": "A"}, {"name": "B"}], location_name="", photo_url=None)
    row = official.map_instance(event, {**instance, "end": None})
    assert (row["location_detail"], row["organizer"], row["location_name"]) == ("101", "A, B", None)
    assert (row["time_end"], row["image_path"]) == (None, None)


def test_maps_times(feed):
    event = find(feed, SWIM)
    utc = official.map_instance(event, {"id": 1, "start": "2026-12-20T03:00:00Z", "end": "2026-12-20T09:00:00Z"})
    # 7 PM to 1 AM Pacific: the end is on the next day, so it isn't stored.
    assert (utc["date_resolved"], utc["time_start"], utc["time_end"]) == ("2026-12-19", "19:00", None)
    assert utc["date_text"] == "Saturday, December 19, 2026"
    days = official.map_instance(event, {
        "id": 1, "all_day": True, "start": "2026-12-19T00:00:00-08:00", "end": "2026-12-20T00:00:00-08:00"})
    assert (days["time_start"], days["time_end"]) == (None, None)
    assert days["date_text"] == "Saturday, December 19, 2026 \u2013 Sunday, December 20, 2026"


@pytest.mark.parametrize("types, tags", [
    (["Social"], ["social"]),
    (["Exhibits", "Arts and Performances"], ["culture"]),
    (["Student Life", "Continuing Education"], ["academic", "social"]),
    (["Health and Wellness"], ["other"]),
    (["Health and Wellness", "Cultural"], ["culture"]),
    ([], ["other"]),
])
def test_maps_tags_without_llm(types, tags):
    assert official.map_tags({"filters": {"event_types": [{"name": t} for t in types]}}) == tags
    assert official.map_tags({"filters": {}}) == ["other"]


def test_known_tags_exist_in_herald():
    from extract import ALLOWED_TAGS
    assert set(official.TAGS_BY_EVENT_TYPE.values()) <= ALLOWED_TAGS


@pytest.mark.parametrize("change", [{"status": "canceled"}, {"private": True}, {"show_in_listings": False}])
def test_skips_unlisted_events(fake, feed, change):
    find(feed, SWIM).update(change)
    assert run()["skipped"] == 3
    assert SWIM not in stored(fake)


@pytest.mark.parametrize("last_date, skipped", [("2026-12-21", False), ("2026-12-22", True)])
def test_skips_all_day_items_longer_than_three_days(last_date, skipped):
    instance = {"all_day": True, "start": "2026-12-19T00:00:00-08:00", "end": None}
    event = {"first_date": "2026-12-19", "last_date": last_date}
    assert official.is_long_all_day(event, instance) is skipped
    assert not official.is_long_all_day(event, {**instance, "all_day": False})
    # Also when a single instance covers the whole range.
    assert official.is_long_all_day({}, {**instance, "end": f"{last_date}T00:00:00-08:00"}) is skipped


def test_rerun_updates_without_duplicating(fake, feed):
    run()
    ids = {k: r["id"] for k, r in stored(fake).items()}
    assert run() == {"added": 0, "updated": 0, "removed": 0, "skipped": 2}
    find(feed, SWIM)["title"] = "Swimming: moved indoors"
    assert run() == {"added": 0, "updated": 1, "removed": 0, "skipped": 2}
    assert stored(fake)[SWIM]["title"] == "Swimming: moved indoors"
    assert {k: r["id"] for k, r in stored(fake).items()} == ids


def test_time_columns_with_seconds_are_not_changes(fake, feed):
    run()
    for row in fake.tables["events"]:
        row["time_start"] = row["time_start"] and row["time_start"] + ":00"
    assert run()["updated"] == 0


def test_removes_only_future_official_events_missing_from_feed(fake, api, feed):
    mine = save(api, scan(api), public=True, date_resolved="2026-12-31").json()["event"]
    run()
    feed.remove(find(feed, BASKETBALL))
    feed.remove(find(feed, HIKE))
    after_hike = NOW.replace(hour=10)  # the hike started at 9, so it stays as a past event
    assert official.import_official_events(after_hike)["removed"] == 1
    assert BASKETBALL not in stored(fake) and HIKE in stored(fake)
    assert api.get(f"/api/events/{mine['id']}").status_code == 200


def test_event_that_becomes_private_is_removed_and_can_come_back(fake, feed):
    run()
    event_id = stored(fake)[SWIM]["id"]
    find(feed, SWIM)["private"] = True
    assert run()["removed"] == 1
    find(feed, SWIM)["private"] = False
    assert run()["added"] == 1
    assert stored(fake)[SWIM]["id"] == event_id


def test_empty_feed_changes_nothing(fake, feed):
    run()
    before = stored(fake)
    feed.clear()
    with pytest.raises(RuntimeError):
        run()
    assert stored(fake) == before


def fake_pages(monkeypatch, pages):
    calls = []

    def get(url, params, timeout):
        calls.append(params)
        status, body = pages[params["page"] - 1]
        return SimpleNamespace(json=lambda: body, raise_for_status=lambda: official.requests.Response.raise_for_status(
            SimpleNamespace(status_code=status, reason="", url=url)))

    monkeypatch.setattr(official.requests, "get", get)
    return calls


def test_follows_next_page(monkeypatch):
    first = {"events": SAMPLE["events"][:4], "page": {"current": 1, "next_page": 2}}
    last = {"events": SAMPLE["events"][4:], "page": {"current": 2, "next_page": None}}
    calls = fake_pages(monkeypatch, [(200, first), (200, last)])
    assert official.fetch_feed() == [e["event"] for e in SAMPLE["events"]]
    assert calls == [{"days": 14, "pp": 100, "page": 1}, {"days": 14, "pp": 100, "page": 2}]


def test_failed_page_changes_nothing(fake, monkeypatch):
    first = {"events": SAMPLE["events"], "page": {"current": 1, "next_page": 2}}
    fake_pages(monkeypatch, [(200, first), (500, {})])
    with pytest.raises(official.requests.HTTPError):
        run()
    assert not fake.tables.get("events")


@pytest.mark.parametrize("configured, headers", [
    ("right", {}),
    ("right", {"X-Import-Secret": "wrong"}),
    ("right", {"X-Import-Secret": "r\u00edght".encode("latin-1")}),
    ("", {"X-Import-Secret": ""}),
    (None, {}),
])
def test_route_needs_the_secret(api, fake, feed, monkeypatch, configured, headers):
    if configured is None:
        monkeypatch.delenv("IMPORT_SECRET", raising=False)
    else:
        monkeypatch.setenv("IMPORT_SECRET", configured)
    assert api.post("/internal/import-official", headers=headers).status_code == 401
    assert not fake.tables.get("events")


def test_route_returns_counts(api, fake, feed, monkeypatch):
    monkeypatch.setenv("IMPORT_SECRET", "right")
    res = api.post("/internal/import-official", headers={"X-Import-Secret": "right"})
    assert res.status_code == 200
    assert res.json() == {"added": 7, "updated": 0, "removed": 0, "skipped": 2}


def test_user_upload_is_checked_against_official_events(api, fake, feed):
    run()
    swim = stored(fake)[SWIM]
    same = {k: swim[k] for k in ("title", "organizer", "location_name", "date_resolved")}
    res = save(api, scan(api), public=True, **same)
    assert res.status_code == 409
    assert res.json()["detail"]["match"]["id"] == swim["id"]


def test_import_skips_the_duplicate_check(api, fake, feed):
    run()
    swim = dict(stored(fake)[SWIM])
    fake.tables["events"].clear()
    same = {k: swim[k] for k in ("title", "organizer", "location_name", "date_resolved")}
    assert save(api, scan(api), public=True, **same).status_code == 200
    assert run()["added"] == 7


def test_users_cannot_change_official_events(api, fake, feed):
    run()
    before = copy.deepcopy(stored(fake)[SWIM])
    url = f"/api/events/{before['id']}"
    assert api.get(url).json()["is_official"] is True
    patch = [{"action": "patch", "field": "title", "value": "x"}]
    assert api.patch(url, headers=auth("bob"), json=patch).status_code == 404
    for path in ("", "/image", "/hard"):
        assert api.delete(url + path, headers=auth("bob")).status_code == 404
    assert stored(fake)[SWIM] == before


def test_purging_a_hotlinked_event_leaves_storage_alone(fake):
    bucket = fake.storage.from_(db.PUBLIC_BUCKET)
    bucket.upload("a.jpg", b"img")
    db.remove_image("https://localist-images.azureedge.net/photos/1/huge/a.jpg")
    assert "a.jpg" in bucket.files
    db.remove_image(bucket.get_public_url("a.jpg"))
    assert bucket.files == {}
