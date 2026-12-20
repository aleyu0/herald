"""Import official events from the UC San Diego campus calendar (Localist)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import requests

from db import (
    get_official_events,
    list_upcoming_official_events,
    soft_delete_official_events,
    upsert_official_events,
)

FEED_URL = "https://calendar.ucsd.edu/api/2/events"
FEED_DAYS = 14
PAGE_SIZE = 100
MAX_PAGES = 50
SOURCE = "ucsd"
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")

# Owns every imported event. Created by migrations/001_official_events.sql.
SYSTEM_USER_ID = "0ff1c1a1-0000-4000-8000-000000000001"

# All-day items that run longer than this are reminders, not events.
MAX_ALL_DAY_DAYS = 3

# Calendar event types with no entry here have no matching Herald tag.
TAGS_BY_EVENT_TYPE = {
    "Academic Programs and Lectures": "academic",
    "Continuing Education": "academic",
    "Science and Technology": "academic",
    "Innovation and Entrepreneurship": "career",
    "Professional Development and Workshops": "career",
    "Social": "social",
    "Student Life": "social",
    "Arts and Performances": "culture",
    "Cultural": "culture",
    "Exhibits": "culture",
}
FALLBACK_TAG = "other"


def fetch_feed() -> list[dict[str, Any]]:
    """Return every event in the feed. Raises rather than returning part of it."""
    events: list[dict[str, Any]] = []
    page: int | None = 1
    for _ in range(MAX_PAGES):
        response = requests.get(
            FEED_URL,
            params={"days": FEED_DAYS, "pp": PAGE_SIZE, "page": page},
            timeout=30,
        )
        response.raise_for_status()
        body = response.json()
        events.extend(item["event"] for item in body["events"])
        page = body["page"]["next_page"]
        if not page:
            return events
    raise RuntimeError(f"UCSD calendar feed has more than {MAX_PAGES} pages.")


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(PACIFIC_TZ)


def is_listed(event: dict[str, Any]) -> bool:
    return (
        event.get("status") == "live"
        and not event.get("private")
        and event.get("show_in_listings") is not False
    )


def is_long_all_day(event: dict[str, Any], instance: dict[str, Any]) -> bool:
    """Whether this is an all-day item covering more than MAX_ALL_DAY_DAYS days.

    The calendar splits a long all-day item into one instance per day, so its
    length comes from the event's overall first and last dates.
    """
    if not instance.get("all_day"):
        return False
    first = last = parse_time(instance["start"]).date()
    if instance.get("end"):
        last = max(last, parse_time(instance["end"]).date())
    if event.get("first_date") and event.get("last_date"):
        first = min(first, date.fromisoformat(event["first_date"]))
        last = max(last, date.fromisoformat(event["last_date"]))
    return (last - first).days + 1 > MAX_ALL_DAY_DAYS


def map_tags(event: dict[str, Any]) -> list[str]:
    types = (event.get("filters") or {}).get("event_types") or []
    tags = {TAGS_BY_EVENT_TYPE[t["name"]] for t in types if t["name"] in TAGS_BY_EVENT_TYPE}
    return sorted(tags) or [FALLBACK_TAG]


def format_day(day: datetime) -> str:
    return f"{day:%A, %B} {day.day}, {day.year}"


def clean(value: str | None) -> str | None:
    return (value or "").strip() or None


def map_instance(event: dict[str, Any], instance: dict[str, Any]) -> dict[str, Any]:
    """Convert one occurrence of a calendar event to a Herald events row."""
    start = parse_time(instance["start"])
    end = parse_time(instance["end"]) if instance.get("end") else None
    all_day = bool(instance.get("all_day"))

    date_text = format_day(start)
    if end and end - start >= timedelta(days=1):
        date_text += f" \u2013 {format_day(end)}"

    # Herald stores one date per event, so an end time on a later day would
    # read as being before the start.
    same_day = end is not None and end.date() == start.date()

    return {
        "source": SOURCE,
        "external_id": f"{event['id']}:{instance['id']}",
        "is_official": True,
        "is_public": True,
        "user_id": SYSTEM_USER_ID,
        "title": event["title"].strip(),
        "date_text": date_text,
        "date_resolved": start.date().isoformat(),
        "time_start": None if all_day else start.strftime("%H:%M"),
        "time_end": end.strftime("%H:%M") if end and same_day and not all_day else None,
        "location_name": clean(event.get("location_name")),
        "location_detail": clean(event.get("room_number")),
        "description": clean(event.get("description_text")),
        "organizer": ", ".join(g["name"].strip() for g in event.get("groups") or []) or None,
        "url": event.get("localist_url"),
        "image_path": event.get("photo_url"),
        "tags": map_tags(event),
        "raw_llm_output": "",
        "deleted_at": None,
    }


def has_changed(row: dict[str, Any], existing: dict[str, Any]) -> bool:
    for field, value in row.items():
        current = existing.get(field)
        if field in ("time_start", "time_end") and current:
            current = current[:5]  # a time column returns HH:MM:SS
        if value != current:
            return True
    return False


def is_future(row: dict[str, Any], now: datetime) -> bool:
    start = (row["date_resolved"], (row.get("time_start") or "")[:5])
    return start > (now.date().isoformat(), now.strftime("%H:%M"))


def import_official_events(now: datetime | None = None) -> dict[str, int]:
    """Sync the calendar feed into the events table and return what changed."""
    now = (now or datetime.now(PACIFIC_TZ)).astimezone(PACIFIC_TZ)
    feed = fetch_feed()
    if not feed:
        # The campus calendar is never empty, so don't wipe everything over a
        # bad response.
        raise RuntimeError("UCSD calendar feed returned no events.")

    rows: dict[str, dict[str, Any]] = {}
    skipped: set[str] = set()
    for event in feed:
        for item in event["event_instances"]:
            instance = item["event_instance"]
            if not is_listed(event) or is_long_all_day(event, instance):
                skipped.add(f"{event['id']}:{instance['id']}")
                continue
            row = map_instance(event, instance)
            rows[row["external_id"]] = row

    existing = {e["external_id"]: e for e in get_official_events(SOURCE, list(rows))}
    added = [
        r for key, r in rows.items()
        if key not in existing or existing[key].get("deleted_at")
    ]
    updated = [
        r for key, r in rows.items()
        if key in existing and not existing[key].get("deleted_at") and has_changed(r, existing[key])
    ]
    upsert_official_events(added + updated)

    removed = [
        e["id"] for e in list_upcoming_official_events(SOURCE, now.date().isoformat())
        if e["external_id"] not in rows and is_future(e, now)
    ]
    soft_delete_official_events(removed)

    return {
        "added": len(added),
        "updated": len(updated),
        "removed": len(removed),
        "skipped": len(skipped),
    }
