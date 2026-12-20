"""Prove that private events and their images stay private.

Runs the real server and db code against an in-memory stand-in for Supabase.
"""

import io
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
import migrate_private_images
import server

ALICE = "aaaaaaaa-0000-4000-8000-000000000001"
BOB = "bbbbbbbb-0000-4000-8000-000000000002"
SECRET = "Secret birthday"


class FakeQuery:
    def __init__(self, rows):
        self.rows, self.filters, self.op, self.negate, self.window = rows, [], ("select", None), False, None

    def _where(self, test):
        if self.negate:
            self.negate = False
            self.filters.append(lambda r: not test(r))
        else:
            self.filters.append(test)
        return self

    @property
    def not_(self):
        self.negate = True
        return self

    def select(self, *_, **__): return self
    def order(self, *_, **__): return self
    def insert(self, row): self.op = ("insert", row); return self
    def upsert(self, rows, on_conflict): self.op = ("upsert", (rows, on_conflict.split(","))); return self
    def in_(self, c, v): return self._where(lambda r: r.get(c) in v)
    def update(self, row): self.op = ("update", row); return self
    def delete(self): self.op = ("delete", None); return self
    def range(self, a, b): self.window = (a, b + 1); return self
    def eq(self, c, v): return self._where(lambda r: r.get(c) == v)
    def is_(self, c, _): return self._where(lambda r: r.get(c) is None)
    def gte(self, c, v): return self._where(lambda r: r.get(c) is not None and r[c] >= v)
    def lt(self, c, v): return self._where(lambda r: r.get(c) is not None and r[c] < v)
    def contains(self, c, v): return self._where(lambda r: set(v) <= set(r.get(c) or []))
    def ilike(self, c, v): return self._where(lambda r: v.strip("%").lower() in (r.get(c) or "").lower())

    def execute(self):
        op, values = self.op
        if op == "insert":
            row = {"id": max([r["id"] for r in self.rows], default=0) + 1,
                   "created_at": datetime.now(timezone.utc).isoformat(), **values}
            self.rows.append(row)
            return SimpleNamespace(data=[dict(row)], count=1)
        if op == "upsert":
            for new in values[0]:
                match = [r for r in self.rows if all(r.get(c) == new[c] for c in values[1])]
                if match:
                    match[0].update(new)
                else:
                    FakeQuery(self.rows).insert(new).execute()
            return SimpleNamespace(data=values[0], count=len(values[0]))
        hits = [r for r in self.rows if all(f(r) for f in self.filters)]
        if self.window:
            hits = hits[slice(*self.window)]
        for r in hits:
            if op == "update":
                r.update(values)
            elif op == "delete":
                self.rows.remove(r)
        return SimpleNamespace(data=[dict(r) for r in hits], count=len(hits))


class FakeBucket:
    def __init__(self, name):
        self.name, self.files = name, {}

    def upload(self, path, file, file_options=None):
        self.files[path] = (file, datetime.now(timezone.utc))

    def download(self, path): return self.files[path][0]

    def remove(self, paths):
        for p in paths:
            self.files.pop(p, None)

    def get_public_url(self, path): return f"https://fake/object/public/{self.name}/{path}"

    def create_signed_url(self, path, seconds):
        return {"signedURL": f"https://fake/object/sign/{self.name}/{path}?token=t&expires={seconds}"}

    def create_signed_urls(self, paths, seconds):
        return [{"path": p, "error": None, **self.create_signed_url(p, seconds)} for p in paths]

    def list(self, folder, options):
        prefix = f"{folder}/" if folder else ""
        files = sorted((p for p in self.files if p.startswith(prefix)), key=lambda p: self.files[p][1])
        start = options.get("offset", 0)
        return [{"name": p[len(prefix):], "created_at": self.files[p][1].isoformat()}
                for p in files[start:start + options["limit"]]]


class FakeSupabase:
    def __init__(self):
        self.tables, self.buckets = {}, {}
        self.storage = SimpleNamespace(from_=lambda n: self.buckets.setdefault(n, FakeBucket(n)))
        users = {"alice": ALICE, "bob": BOB}
        self.auth = SimpleNamespace(get_user=lambda t: SimpleNamespace(
            user=SimpleNamespace(id=users[t], email=f"{t}@example.com")))

    def table(self, name):
        return FakeQuery(self.tables.setdefault(name, []))


@pytest.fixture
def fake(monkeypatch, tmp_path):
    fake = FakeSupabase()
    monkeypatch.setattr(db, "_client", fake)
    monkeypatch.setattr(server, "UPLOADS_DIR", tmp_path)
    preview = {**{f: None for f in db.EVENT_FIELDS}, "title": "Misread title", "tags": []}
    monkeypatch.setattr(server, "extract_event_with_raw", lambda *a, **k: (dict(preview), "{}", True, 1, 1))
    monkeypatch.setattr(server, "classify_tags", lambda *a: ["social"])
    monkeypatch.setattr(server, "process_correction_hint", lambda *a: "hint")
    return fake


@pytest.fixture
def api(fake):
    return TestClient(server.app)  # not entered, so startup tasks don't run


def auth(user): return {"Authorization": f"Bearer {user}"}


def scan(api, user="alice"):
    png = io.BytesIO()
    Image.effect_noise((64, 64), 80).save(png, "PNG")
    res = api.post("/api/events/scan", headers=auth(user), files={"file": ("f.png", png.getvalue(), "image/png")})
    assert res.status_code == 200, res.text
    return res.json()


def save(api, scanned, public, user="alice", **extra):
    return api.post("/api/events", headers=auth(user), json={
        "image_path": scanned["image_path"], "image_hash": scanned["image_hash"],
        "raw_llm_output": scanned["raw_llm_output"], "original_extraction": scanned["preview"],
        "is_public": public, "title": SECRET, "organizer": "Alice",
        "date_resolved": (date.today() + timedelta(days=7)).isoformat(), "tags": ["social"], **extra,
    })


@pytest.fixture
def private_event(api):
    return save(api, scan(api), public=False).json()["event"]


def test_second_user_cannot_star_private_event(api, fake, private_event):
    res = api.post(f"/api/events/{private_event['id']}/interest", headers=auth("bob"))
    assert res.status_code == 404
    assert SECRET not in res.text
    assert not [r for r in fake.tables["interested_events"] if r["user_id"] == BOB]
    # Same answer as an event that doesn't exist, so it can't be used to probe IDs.
    missing = api.post("/api/events/999/interest", headers=auth("bob"))
    assert (missing.status_code, missing.json()) == (res.status_code, res.json())


def test_interested_list_hides_private_event_starred_before_the_fix(api, fake, private_event):
    fake.table("interested_events").insert({"event_id": private_event["id"], "user_id": BOB}).execute()
    assert api.get("/api/events/interested", headers=auth("bob")).json() == []
    mine = api.get("/api/events/interested", headers=auth("alice")).json()
    assert [e["id"] for e in mine] == [private_event["id"]]


@pytest.mark.parametrize("user", ["bob", None])
def test_no_other_route_exposes_private_event(api, private_event, user):
    headers = auth(user) if user else {}
    eid = private_event["id"]
    if user:
        api.post("/api/follow/organizer", headers=headers, json={"organizer_name": "Alice"})
        api.post("/api/follow/tag", headers=headers, json={"tag": "social"})
    for path in ["", "/past", "/deleted", "/interested", "/following", f"/{eid}", f"/{eid}/export"]:
        assert SECRET not in api.get(f"/api/events{path}", headers=headers).text, path
    assert SECRET not in api.get("/api/search?q=secret", headers=headers).text
    for changes in ([], [{"action": "patch", "field": "title", "value": "x"}]):
        res = api.patch(f"/api/events/{eid}", headers=headers, json=changes)
        assert res.status_code in (401, 404) and SECRET not in res.text


def test_second_user_cannot_delete_private_image(api, fake, private_event):
    before = set(fake.buckets[db.PRIVATE_BUCKET].files)
    assert api.delete(f"/api/events/{private_event['id']}/image", headers=auth("bob")).status_code == 404
    assert set(fake.buckets[db.PRIVATE_BUCKET].files) == before


def test_starring_public_event_still_works(api):
    event = save(api, scan(api), public=True).json()["event"]
    assert api.post(f"/api/events/{event['id']}/interest", headers=auth("bob")).status_code == 200
    assert [e["id"] for e in api.get("/api/events/interested", headers=auth("bob")).json()] == [event["id"]]


def test_private_image_is_signed_and_never_in_public_bucket(api, fake, private_event):
    for event in (private_event, api.get(f"/api/events/{private_event['id']}", headers=auth("alice")).json()):
        assert "/object/sign/flyers-private/events/" in event["image_path"]
    assert fake.storage.from_(db.PUBLIC_BUCKET).files == {}
    assert [p.split("/")[0] for p in fake.buckets[db.PRIVATE_BUCKET].files] == ["events"]


def test_public_image_is_published_on_save(api, fake):
    event = save(api, scan(api), public=True).json()["event"]
    assert "/object/public/flyers/" in event["image_path"]
    assert len(fake.buckets[db.PUBLIC_BUCKET].files) == 1
    assert fake.buckets[db.PRIVATE_BUCKET].files == {}


def test_cannot_save_someone_elses_scan_or_an_arbitrary_url(api):
    scanned = scan(api, "alice")
    assert save(api, scanned, public=True, user="bob").status_code == 400
    assert save(api, {**scanned, "image_path": "https://evil.example/x.png"}, public=True).status_code == 400


def test_unsaved_scans_are_deleted_after_a_day(api, fake, private_event):
    scan(api)
    scan(api)
    files = fake.buckets[db.PRIVATE_BUCKET].files
    old, recent = [p for p in files if p.startswith("drafts/")]
    files[old] = (files[old][0], datetime.now(timezone.utc) - timedelta(hours=25))
    assert db.purge_old_drafts() == 1
    assert old not in files and recent in files
    assert any(p.startswith("events/") for p in files)


def test_failed_scan_leaves_no_image(api, fake, monkeypatch):
    monkeypatch.setattr(server, "extract_event_with_raw", lambda *a, **k: ({}, "", False, 1, 1))
    with pytest.raises(AssertionError):
        scan(api)
    assert fake.buckets[db.PRIVATE_BUCKET].files == {}


def test_only_public_edits_become_shared_corrections(api, fake, private_event):
    assert fake.tables.get("corrections", []) == []
    save(api, scan(api), public=True, title="Public title")
    assert "Public title" in [c["corrected_value"] for c in fake.tables["corrections"]]


def test_migration_moves_old_private_images_and_orphans(fake, monkeypatch):
    public = fake.storage.from_(db.PUBLIC_BUCKET)
    for name in ("priv.png", "pub.png", "orphan.png"):
        public.upload(name, b"img")
        public.files[name] = (b"img", datetime.now(timezone.utc) - timedelta(days=30))
    public.upload("recent.png", b"img")
    for name, is_public in (("priv.png", False), ("pub.png", True)):
        fake.table("events").insert({"image_path": public.get_public_url(name), "is_public": is_public}).execute()

    monkeypatch.setattr(sys, "argv", ["migrate"])
    migrate_private_images.main()
    assert len(public.files) == 4  # dry run changes nothing

    monkeypatch.setattr(sys, "argv", ["migrate", "--apply", "--delete-orphans"])
    migrate_private_images.main()
    assert set(public.files) == {"pub.png", "recent.png"}
    assert fake.tables["events"][0]["image_path"] == "flyers-private/events/priv.png"
    assert "events/priv.png" in fake.buckets[db.PRIVATE_BUCKET].files
