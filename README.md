# Herald

https://github.com/aleyu0/herald


Herald is a multi-user event discovery platform for UCSD. Users can upload or take a picture of event flyers, which gets sent to an LLM to extract the structured information, and the event can be saved as public or private. Public events are shown on all user's feeds while private events are only seen on the uploaded user's feed. Event detail pages have stable URLs for sharing and an .ics download link for adding to any calendar app. 

## How it works

The frontend is built with Next.js and deployed on Vercel. The backend is a FastAPI server running on Render, built from the `Dockerfile` in the repo root. Supabase handles the database, authentication, and image storage. LLM calls go through Cloudflare AI Gateway, which holds the provider key, so the backend only needs a Cloudflare API token.

A small Cloudflare Worker in `keepalive/` requests the API every 10 minutes so that Render's free plan doesn't put the backend to sleep. Render gives each workspace 750 free instance hours a month, and running nonstop uses up to 744, so this only fits if Herald is the only free Render service in the workspace.

Public events are also imported every day from the [UC San Diego campus calendar](https://calendar.ucsd.edu) and shown with an "Official" badge. The same Worker calls `POST /internal/import-official` with a shared secret, and `official.py` reads the next 14 days of the calendar's public API, adds new events, updates changed ones, and removes upcoming ones that are no longer listed. Imported events belong to a system account that nobody can sign in to, so users can't edit or delete them. Tags are mapped from the calendar's own event types without an LLM call, and images are linked rather than copied. The database changes for this are in `migrations/`.

The flyer scanning pipeline runs a multi-stage deduplication check. The uploaded image is first checked using pHash to see if it is an identical or near-identical image to an existing event. If it passes, the LLM extracts the event fields and returns a structured result for the user to review. When the user presses save, a second check runs against other public events on the same date using weighted fuzzy scoring on title, organizer, and location similarity. A separate lightweight LLM call classifies the event into one or more tags from a fixed set.

User corrections are stored in the corrections table when a user edits the extracted fields before saving a public event. Edits to private events are not recorded, because the summaries are shared across all users. Rather than injecting all corrections into every future scan, they are periodically summarized into a correction_summaries table by a separate LLM call. This keeps the prompt size bounded as corrections scale.

Flyer images use two Supabase Storage buckets. `flyers` is public and holds images for public events. `flyers-private` is private and holds images for private events, which the API serves through signed URLs that expire after an hour. Every scan starts in `flyers-private/drafts` and moves to its final place when the event is saved. An hourly task in the backend deletes drafts older than 24 hours.

Auth is handled by Supabase. The backend uses the service role key for all writes, which bypasses row-level security but requires an explicit user_id on every insert. The browser uses the anon key so that unauthenticated users cannot access private events. When the backend receives a request, it checks the user's token by asking Supabase directly through `supabase.auth.get_user(token)` so that it keeps the backend decoupled from whatever signing algorithm Supabase uses internally.

The feed supports tag filtering via chips at the top, a debounced search bar for finding events by title, organizer, or description, and a Following section that surfaces events from organizers and tags the user has followed. Users can star events to mark them as interested, which populates a dedicated /interested page. Event owners can edit their events from the detail page. Events can also be added manually without a flyer through a form on the upload page.

## Tests

`tests/test_privacy.py` runs the real API code against an in-memory stand-in for Supabase, and checks that one user can't reach another user's private events or images. `tests/test_official.py` checks the campus calendar import against a saved sample of the calendar's API response:

```
pip install -r requirements.txt pytest httpx
python -m pytest tests
```

## Eval and test data

There is no automated eval harness for Herald. The deduplication pipeline was tested component by component against a fixed dataset built around a single UCSD event flyer: a clean screenshot, a cropped version of the same screenshot, a straight-on photograph of the flyer, and a photograph taken at an angle. This dataset was used to determine what each pre-extraction method could and couldn't handle reliably.

See `DESIGN.md` for more details on the evaluation.

