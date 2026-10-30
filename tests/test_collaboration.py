"""Behavioral checks for invitations, composition, interrupted transfer and migration."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid
from unittest.mock import patch

from starlette.testclient import TestClient
from coat.server import make_app
from coat.store import Store, StoreError
from coat.kernel import publisher


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        runtime = Path(__file__).resolve().parents[1] / ".coat"
        runtime.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=runtime)
        self.root = Path(self.tmp.name)
        self.source = self.root / "article.txt"
        self.source.write_text("PRIVATE | first | second | unchanged")
        self.store = Store(self.root / "state")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def task(self, word="first"):
        text = self.source.read_text()
        start = text.index(word)
        return self.store.create_task(
            {"kind": "text.replace", "title": word, "config": {}},
            binding={"path": str(self.source), "start": start, "end": start + len(word)},
        )

    def contribute(self, task, replacement="updated", token=None, key=None):
        return self.store.submit(
            token or task["guest_url"].rsplit("/", 1)[-1],
            {
                "submission_key": key or str(uuid.uuid4()),
                "contributor": "Guest",
                "result": {"replacement": replacement},
            },
        )

    def selection(self, t, s):
        return {"task_id": t["id"], "submission_id": s["id"]}

    def test_two_independent_invitations_can_be_revoked_separately(self):
        task = self.task()
        a = self.store.collaboration.invite(task["id"], "A")
        b = self.store.collaboration.invite(task["id"], "B")
        self.store.collaboration.revoke(a["id"])
        with self.assertRaises(StoreError):
            self.store.get_guest_task(a["url"].rsplit("/", 1)[-1])
        token = b["url"].rsplit("/", 1)[-1]
        shared = self.store.get_guest_task(token)
        self.assertEqual(shared["context"]["text"], "first")
        self.assertNotIn("PRIVATE", json.dumps(shared))
        self.assertEqual(shared["contributor"], "B")
        self.contribute(task, token=token)
        self.assertEqual(len(self.store.collaboration.guest_receipts(token)), 1)

    def test_disjoint_tasks_return_one_file_and_one_receipt(self):
        a, b = self.task("first"), self.task("second")
        sa, sb = self.contribute(a, "ONE"), self.contribute(b, "TWO")
        preview = self.store.collaboration.preview([self.selection(a, sa), self.selection(b, sb)])
        self.assertEqual(len(preview["outputs"]), 1)
        operation = self.store.collaboration.accept(preview["id"])
        self.assertEqual(operation["status"], "applied")
        self.assertEqual(Path(operation["outputs"][0]["path"]).read_text(), "PRIVATE | ONE | TWO | unchanged")
        for task in (a, b):
            self.assertEqual(
                self.store.get_task(task["id"])["submissions"][0]["application"]["operation_id"],
                preview["id"],
            )
        stamp = Path(operation["outputs"][0]["path"]).stat().st_mtime_ns
        self.store.collaboration.accept(preview["id"])
        self.assertEqual(Path(operation["outputs"][0]["path"]).stat().st_mtime_ns, stamp)

    def test_overlap_and_mixed_base_cannot_compose(self):
        a, b = self.task(), self.task()
        sa, sb = self.contribute(a, "ONE"), self.contribute(b, "TWO")
        with self.assertRaises(StoreError) as error:
            self.store.collaboration.preview([self.selection(a, sa), self.selection(b, sb)])
        self.assertEqual(error.exception.code, "composition_conflict")
        self.source.write_text(self.source.read_text() + "!")
        c = self.task("second")
        sc = self.contribute(c)
        with self.assertRaises(StoreError):
            self.store.collaboration.preview([self.selection(a, sa), self.selection(c, sc)])

    def test_accepting_old_preview_cannot_overwrite_new_decision(self):
        task = self.task()
        sub = self.contribute(task)
        a = self.store.collaboration.preview([self.selection(task, sub)])
        b = self.store.collaboration.preview([self.selection(task, sub)])
        self.store.collaboration.accept(a["id"])
        with self.assertRaises(StoreError):
            self.store.collaboration.accept(b["id"])

    def test_multi_preview_cannot_be_accepted_through_single_review(self):
        a, b = self.task("first"), self.task("second")
        sa, sb = self.contribute(a), self.contribute(b)
        preview = self.store.collaboration.preview([self.selection(a, sa), self.selection(b, sb)])
        with self.assertRaises(StoreError):
            self.store.review(a["id"], sa["id"], {"decision": "accepted", "preview_id": preview["id"]})

    def test_public_listener_does_not_expose_owner_routes_even_with_token(self):
        app = make_app(self.store, role="guest", allowed_hosts={"testserver"}, root=self.root)
        with TestClient(app) as client:
            response = client.get(
                "/api/v2/owner/tasks", headers={"Authorization": "Bearer " + self.store.owner_token}
            )
            self.assertEqual(response.status_code, 404)
            response = client.post(
                "/api/v2/owner/sources/inspect",
                json={"path": str(self.source)},
                headers={"Authorization": "Bearer " + self.store.owner_token},
            )
            self.assertEqual(response.status_code, 404)

    def test_source_picker_is_local_and_rooted(self):
        app = make_app(self.store, role="owner", allowed_hosts={"testserver"}, root=self.root)
        with TestClient(app) as client:
            headers = {"Authorization": "Bearer " + self.store.owner_token}
            self.assertEqual(client.get("/api/v2/owner/sources", headers=headers).status_code, 200)
            self.assertEqual(client.get("/api/v2/owner/sources?path=/etc", headers=headers).status_code, 400)
            self.assertEqual(client.get("/api/v2/owner/sources").status_code, 401)
            response = client.post(
                "/api/v2/owner/sources/tasks",
                headers=headers,
                json={"path": str(self.source), "scope": {"start": 10, "end": 15}, "title": "Share"},
            )
            self.assertEqual(response.status_code, 201)

    def test_upload_retries_restarts_and_scope(self):
        task = self.task()
        a = task["guest_url"].rsplit("/", 1)[-1]
        b = self.store.collaboration.invite(task["id"], "B")["url"].rsplit("/", 1)[-1]
        data = b"abcdef"
        ident = str(uuid.uuid4())
        body = {
            "id": ident,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "media_type": "application/octet-stream",
        }
        self.store.uploads.create(a, body)
        self.store.uploads.put(a, ident, 0, b"abc")
        self.assertEqual(self.store.uploads.put(a, ident, 0, b"abc")["offset"], 3)
        with self.assertRaises(StoreError):
            self.store.uploads.status(b, ident)
        with self.assertRaises(StoreError):
            self.store.uploads.finish(a, ident)
        # An interrupted write can leave bytes beyond the committed offset.
        with self.store.uploads.path(ident).open("ab") as f:
            f.write(b"WRONG")
        self.store.close()
        self.store = Store(self.root / "state")
        self.assertEqual(self.store.uploads.create(a, body)["offset"], 3)
        self.store.uploads.put(a, ident, 3, b"def")
        self.store.uploads.finish(a, ident)
        self.assertEqual(self.store.uploads.resolve(a, {"file": {"upload_id": ident}})["file"].data, data)
        with self.assertRaises(StoreError):
            self.store.uploads.put(a, ident, 0, b"xxx")

    def test_upload_final_digest_and_revocation(self):
        task = self.task()
        invitation = task["invitations"][0]
        token = task["guest_url"].rsplit("/", 1)[-1]
        ident = str(uuid.uuid4())
        self.store.uploads.create(
            token,
            {
                "id": ident,
                "size": 3,
                "sha256": hashlib.sha256(b"abc").hexdigest(),
                "media_type": "text/plain",
            },
        )
        self.store.uploads.put(token, ident, 0, b"bad")
        with self.assertRaises(StoreError):
            self.store.uploads.finish(token, ident)
        self.store.collaboration.revoke(invitation["id"])
        with self.assertRaises(StoreError):
            self.store.uploads.status(token, ident)

    def test_saved_composition_recovers_without_replanning(self):
        a, b = self.task("first"), self.task("second")
        sa, sb = self.contribute(a, "ONE"), self.contribute(b, "TWO")
        preview = self.store.collaboration.preview([self.selection(a, sa), self.selection(b, sb)])
        original = publisher.publish_new

        def crash(path, data):
            original(path, data)
            raise SystemExit(23)

        with patch.object(publisher, "publish_new", side_effect=crash):
            with self.assertRaises(SystemExit):
                self.store.collaboration.accept(preview["id"])
        self.store.close()
        self.store = Store(self.root / "state")
        with patch.object(
            self.store.registry.get("text.replace"), "compose", side_effect=AssertionError("Replanned")
        ):
            operations = self.store.collaboration.resume()
        self.assertEqual(operations[0]["status"], "applied")
        for task in (a, b):
            self.assertEqual(
                self.store.get_task(task["id"])["submissions"][0]["application"]["status"], "applied"
            )

    def test_submission_key_cannot_claim_another_invitation_receipt(self):
        task = self.task()
        first = task["guest_url"].rsplit("/", 1)[-1]
        other = self.store.collaboration.invite(task["id"], "Other")
        payload = {
            "submission_key": str(uuid.uuid4()),
            "contributor": "Same name",
            "result": {"replacement": "changed"},
        }
        self.store.submit(first, payload)
        with self.assertRaises(StoreError) as failure:
            self.store.submit(other["url"].rsplit("/", 1)[-1], payload)
        self.assertEqual(failure.exception.code, "idempotency_conflict")

    def test_unclaimed_upload_file_recovers_and_closed_staging_is_reclaimed(self):
        task = self.task()
        token = task["guest_url"].rsplit("/", 1)[-1]
        ident = str(uuid.uuid4())
        path = self.store.uploads.path(ident)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"uncommitted")
        self.store.uploads.create(
            token,
            {
                "id": ident,
                "size": 3,
                "sha256": hashlib.sha256(b"abc").hexdigest(),
                "media_type": "text/plain",
            },
        )
        self.store.uploads.put(token, ident, 0, b"abc")
        self.store.uploads.finish(token, ident)
        self.assertEqual(self.store.uploads.prune(), 0)
        self.store.collaboration.revoke(task["invitations"][0]["id"])
        self.assertEqual(self.store.uploads.prune(), 1)
        self.assertFalse(path.exists())

    def test_schema_two_migration_preserves_existing_links_and_decisions(self):
        task = self.task()
        sub = self.contribute(task)
        preview = self.store.preview(task["id"], sub["id"])
        self.store.review(task["id"], sub["id"], {"decision": "accepted", "preview_id": preview["id"]})
        self.store.close()
        with closing(sqlite3.connect(self.root / "state/kernel.sqlite3")) as db, db:
            db.execute("DROP TABLE operation_members")
            db.execute("DROP TABLE uploads")
            db.execute("DROP TABLE invitations")
            db.execute("PRAGMA user_version=2")
        self.store = Store(self.root / "state")
        self.assertEqual(
            self.store.get_guest_task(task["guest_url"].rsplit("/", 1)[-1])["context"]["text"], "first"
        )
        self.assertEqual(
            self.store.get_task(task["id"])["submissions"][0]["application"]["status"], "applied"
        )
        self.assertEqual(self.store.collaboration.resume(), [])
        backup = self.root / "state/kernel-v2-backup.sqlite3"
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
