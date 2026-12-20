"""One-off cleanup: move existing private events' flyers out of the public bucket.

Run after the new backend is deployed. Needs SUPABASE_URL and
SUPABASE_SERVICE_ROLE_KEY in .env. Prints what it would do unless --apply is given.

    python migrate_private_images.py                          # dry run
    python migrate_private_images.py --apply                  # move private images
    python migrate_private_images.py --apply --delete-orphans # also delete images no event uses
"""

import argparse
from datetime import datetime, timezone

from db import DRAFT_MAX_AGE, PRIVATE_BUCKET, PUBLIC_BUCKET, get_client, image_location


def fetch_events_with_images() -> list[dict]:
    """All events with an image, including soft-deleted ones, read in pages."""
    rows: list[dict] = []
    while True:
        page = (
            get_client().table("events")
            .select("id, image_path, is_public")
            .not_.is_("image_path", "null")
            .order("id")
            .range(len(rows), len(rows) + 499)
            .execute()
        ).data
        if not page:
            return rows
        rows.extend(page)


def list_public_files() -> list[dict]:
    files: list[dict] = []
    while True:
        page = get_client().storage.from_(PUBLIC_BUCKET).list(
            "", {"limit": 100, "offset": len(files), "sortBy": {"column": "name", "order": "asc"}}
        )
        if not page:
            return files
        files.extend(page)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="make the changes")
    parser.add_argument("--delete-orphans", action="store_true", help="also delete images no event uses")
    args = parser.parse_args()
    storage = get_client().storage

    events = fetch_events_with_images()
    used_publicly = {
        path for bucket, path in (image_location(e["image_path"]) for e in events if e["is_public"])
        if bucket == PUBLIC_BUCKET
    }

    for event in events:
        bucket, name = image_location(event["image_path"])
        if event["is_public"] or bucket != PUBLIC_BUCKET:
            continue
        print(f"event {event['id']}: move {name} to {PRIVATE_BUCKET}")
        if not args.apply:
            continue
        path = f"events/{name}"
        storage.from_(PRIVATE_BUCKET).upload(
            path=path,
            file=storage.from_(PUBLIC_BUCKET).download(name),
            file_options={"content-type": "image/png", "upsert": "true"},
        )
        get_client().table("events").update(
            {"image_path": f"{PRIVATE_BUCKET}/{path}"}
        ).eq("id", event["id"]).execute()
        if name not in used_publicly:
            storage.from_(PUBLIC_BUCKET).remove([name])

    # Compare against every image an event still uses. Skip recent files, which
    # may belong to a scan someone is reviewing.
    used = {image_location(e["image_path"])[1].split("/")[-1] for e in events}
    cutoff = datetime.now(timezone.utc) - DRAFT_MAX_AGE
    for file in list_public_files():
        created = file.get("created_at")
        if file["name"] in used or not created or datetime.fromisoformat(created) > cutoff:
            continue
        print(f"orphan: {file['name']} (created {created})")
        if args.apply and args.delete_orphans:
            storage.from_(PUBLIC_BUCKET).remove([file["name"]])

    if not args.apply:
        print("Dry run: nothing was changed.")


if __name__ == "__main__":
    main()
