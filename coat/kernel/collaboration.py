"""Invitation capabilities and immutable, multi-contribution review plans."""

import json
import secrets
import uuid

from coat.contracts import Selection
from . import KernelError, _dump, _iso, _object, _sha, _text


def migrate(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS invitations (id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id), token TEXT UNIQUE NOT NULL, token_hash TEXT UNIQUE NOT NULL, label TEXT NOT NULL, state TEXT NOT NULL, expires_at TEXT NOT NULL)"
    )
    db.execute(
        "INSERT OR IGNORE INTO invitations SELECT id,id,token,token_hash,'','open',expires_at FROM tasks"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS uploads (id TEXT PRIMARY KEY, invitation_id TEXT NOT NULL REFERENCES invitations(id), media_type TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, offset INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'uploading', created_at TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS operation_members (operation_id TEXT NOT NULL REFERENCES operations(id), task_id TEXT NOT NULL REFERENCES tasks(id), submission_id TEXT NOT NULL REFERENCES submissions(id), task_digest TEXT NOT NULL, submission_digest TEXT NOT NULL, PRIMARY KEY(operation_id,submission_id))"
    )
    db.execute("CREATE INDEX IF NOT EXISTS invitation_task ON invitations(task_id)")


class Collaboration:
    def __init__(self, kernel):
        self.kernel = kernel

    def _insert_invitation(self, task_id, token, expires_at, label=""):
        ident = str(uuid.uuid4())
        self.kernel._db.execute(
            "INSERT INTO invitations VALUES (?,?,?,?,?,?,?)",
            (ident, task_id, token, _sha(token.encode()), label, "open", expires_at),
        )
        return ident

    def list_invitations(self, task_id):
        return [
            {
                "id": r["id"],
                "label": r["label"],
                "status": r["state"],
                "expires_at": r["expires_at"],
                "url": self.kernel.public_url + "/c/" + r["token"],
            }
            for r in self.kernel._db.execute(
                "SELECT * FROM invitations WHERE task_id=? ORDER BY rowid", (task_id,)
            )
        ]

    def invite(self, task_id, label=""):
        k = self.kernel
        label = _text(label, "label", 100)
        with k._transaction():
            task = k._row(task_id)
            if task["state"] != "open":
                raise KernelError(
                    "Reopen the work with a new task before inviting someone.", "capability_closed", 410
                )
            if (
                k._db.execute("SELECT COUNT(*) FROM invitations WHERE task_id=?", (task_id,)).fetchone()[0]
                >= 50
            ):
                raise KernelError("This task already has 50 invitations.", "invitation_limit", 429)
            ident = self._insert_invitation(task_id, secrets.token_urlsafe(32), task["expires_at"], label)
            return next(i for i in self.list_invitations(task_id) if i["id"] == ident)

    def revoke(self, invitation_id):
        with self.kernel._transaction():
            changed = self.kernel._db.execute(
                "UPDATE invitations SET state='revoked' WHERE id=?", (invitation_id,)
            ).rowcount
            if not changed:
                raise KernelError("Invitation not found.", "not_found", 404)
        return {"id": invitation_id, "status": "revoked"}

    def guest_receipts(self, token):
        k = self.kernel
        with k._lock:
            task = k._guest_row(token)
            bodies = [
                json.loads(r[0])
                for r in k._db.execute("SELECT body FROM submissions WHERE task_id=?", (task["id"],))
            ]
        return [
            {"id": b["id"], "status": b["status"], "delivery": (b.get("application") or {}).get("status")}
            for b in bodies
            if b.get("invitation_id") == task["invitation_id"]
        ]

    def members(self, operation):
        rows = self.kernel._db.execute(
            "SELECT task_id,submission_id,task_digest,submission_digest FROM operation_members WHERE operation_id=? ORDER BY rowid",
            (operation["id"],),
        ).fetchall()
        if rows:
            return [dict(r) for r in rows]
        plan = json.loads(operation["plan"])
        return [
            {
                "task_id": operation["task_id"],
                "submission_id": operation["submission_id"],
                "task_digest": plan["task_digest"],
                "submission_digest": plan["submission_digest"],
            }
        ]

    def preview(self, selections):
        if not isinstance(selections, list) or not 1 <= len(selections) <= 32:
            raise KernelError("Select between one and 32 contributions.")
        k = self.kernel
        members, inputs, kinds, seen = [], [], set(), set()
        with k._lock:
            for item in selections:
                if not isinstance(item, dict) or set(item) - {"task_id", "submission_id", "options"}:
                    raise KernelError("Each selection identifies a task, contribution and review options.")
                tid, sid = item.get("task_id"), item.get("submission_id")
                if sid in seen:
                    raise KernelError("Select each contribution once.")
                seen.add(sid)
                task, submission = k._row(tid), k._submission_row(tid, sid)
                body, sub = json.loads(task["body"]), json.loads(submission["body"])
                if sub["status"] != "pending":
                    raise KernelError("A selected contribution was already reviewed.", "review_conflict", 409)
                kinds.add((body["kind"], body["adapter_version"]))
                k._load_assets(json.loads(task["assets"]))
                inputs.append(
                    Selection(
                        tid,
                        sid,
                        body["context"],
                        json.loads(task["binding"]) if task["binding"] else None,
                        sub["result"],
                        k._load_assets(json.loads(submission["assets"])),
                        sub["contributor"],
                        _object(item.get("options", {}), "options"),
                    )
                )
                members.append(
                    {
                        "task_id": tid,
                        "submission_id": sid,
                        "task_digest": k._task_digest(task),
                        "submission_digest": submission["fingerprint"],
                    }
                )
        if len(kinds) != 1:
            raise KernelError(
                "Compose contributions of the same task type and adapter version.",
                "composition_conflict",
                409,
            )
        kind, version = next(iter(kinds))
        adapter = k._adapter(kind, version)
        oid = str(uuid.uuid4())
        export = k.data_dir / "exports" / oid
        if len(inputs) == 1:
            i = inputs[0]
            change = k._adapter_call(
                adapter.plan, i.context, i.binding, i.result, i.assets, i.options, oid, export
            )
        else:
            if not hasattr(adapter, "compose"):
                raise KernelError(
                    "This adapter accepts one contribution at a time.", "composition_unsupported", 409
                )
            change = k._adapter_call(adapter.compose, inputs, oid, export)
        summary, checks, writes = k._stage_change(change, oid)
        plan = {
            "summary": summary,
            "options": {i.submission_id: i.options for i in inputs},
            "checks": checks,
            "writes": writes,
            "kind": kind,
            "adapter_version": version,
            "task_digest": members[0]["task_digest"],
            "submission_digest": members[0]["submission_digest"],
        }
        with k._transaction():
            for m in members:
                if (
                    json.loads(k._submission_row(m["task_id"], m["submission_id"])["body"])["status"]
                    != "pending"
                ):
                    raise KernelError(
                        "A contribution was reviewed while preparing this preview.", "review_conflict", 409
                    )
            k._db.execute(
                "INSERT INTO operations VALUES (?,?,?,?,?,?,?)",
                (
                    oid,
                    members[0]["task_id"],
                    members[0]["submission_id"],
                    "prepared",
                    _dump(plan),
                    None,
                    _iso(),
                ),
            )
            for m in members:
                k._db.execute(
                    "INSERT INTO operation_members VALUES (?,?,?,?,?)",
                    (oid, m["task_id"], m["submission_id"], m["task_digest"], m["submission_digest"]),
                )
        return k.get_operation(oid)

    def accept(self, operation_id):
        k = self.kernel
        with k._transaction():
            operation = k._operation_row(operation_id)
            if operation["state"] != "prepared":
                if all(
                    json.loads(k._submission_row(m["task_id"], m["submission_id"])["body"]).get("preview_id")
                    == operation_id
                    for m in self.members(operation)
                ):
                    return k.get_operation(operation_id)
                raise KernelError("This preview can no longer be accepted.", "preview_conflict", 409)
            for m in self.members(operation):
                row = k._submission_row(m["task_id"], m["submission_id"])
                body = json.loads(row["body"])
                if body["status"] != "pending":
                    raise KernelError("A selected contribution was already reviewed.", "review_conflict", 409)
                body.update(
                    status="accepted",
                    preview_id=operation_id,
                    reviewed_at=_iso(),
                    review_note="",
                    application={"operation_id": operation_id, "status": "applying", "outputs": []},
                )
                k._db.execute("UPDATE submissions SET body=? WHERE id=?", (_dump(body), row["id"]))
            k._db.execute("UPDATE operations SET state='applying' WHERE id=?", (operation_id,))
        k._apply(operation_id, recovery=False)
        return k.get_operation(operation_id)

    def resume(self):
        with self.kernel._lock:
            operations = [
                r[0] for r in self.kernel._db.execute("SELECT id FROM operations WHERE state='applying'")
            ]
        return [self.kernel.recover(ident) for ident in operations]
