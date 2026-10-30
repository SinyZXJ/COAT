"""Domain-independent collaboration storage and durable, new-file delivery."""

from __future__ import annotations

import base64
import binascii
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from urllib.parse import urlsplit
import uuid

from coat.contracts import Asset, AdapterError
from . import publisher, schema

SCHEMA_VERSION = 3
MAX_ASSET_BYTES = 24 * 1024 * 1024
MAX_METADATA_BYTES = 256 * 1024
MAX_PRIVATE_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = 128 * 1024 * 1024
MAX_SUBMISSIONS = 20


class KernelError(ValueError):
    def __init__(self, message, code="invalid_request", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _object(value, name, limit=MAX_METADATA_BYTES):
    if not isinstance(value, dict):
        raise KernelError(f"{name} must be an object.")
    try:
        encoded = _dump(value)
        if len(encoded.encode()) > limit:
            raise KernelError(f"{name} exceeds its size limit.", "metadata_too_large", 413)
        return json.loads(encoded)
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        if isinstance(exc, KernelError):
            raise
        raise KernelError(f"{name} must contain finite JSON data.") from exc


def _text(value, name, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise KernelError(
            f"{name} must be {'nonempty ' if required else ''}text of at most {limit} characters."
        )
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise KernelError(f"{name} must contain valid UTF-8 text.") from exc
    if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise KernelError(f"{name} contains unsupported control characters.")
    return value.strip()


def _now():
    return datetime.now(timezone.utc)


def _iso(value=None):
    return (value or _now()).isoformat().replace("+00:00", "Z")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _media_type(value):
    if (
        not isinstance(value, str)
        or len(value) > 120
        or not re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+(?:;[ A-Za-z0-9=_.-]+)?", value)
    ):
        raise KernelError("Assets require a valid media type.")
    return value


def _asset_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value):
        raise KernelError(
            "Asset identifiers must start with a letter or digit and use only letters, digits, dots, underscores or hyphens."
        )
    return value


class Kernel:
    def __init__(self, data_dir, public_url="http://127.0.0.1:8765", *, registry):
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.public_url = public_url.rstrip("/")
        parsed = urlsplit(self.public_url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
        ):
            raise ValueError("public_url must be an HTTP(S) origin without a path or credentials.")
        self.registry = registry
        self._lock = threading.RLock()
        self.db_path = self.data_dir / "kernel.sqlite3"
        self._db = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA synchronous=FULL")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version and version < SCHEMA_VERSION:
            backup_path = self.data_dir / f"kernel-v{version}-backup.sqlite3"
            if not backup_path.exists():
                backup = sqlite3.connect(backup_path)
                try:
                    self._db.backup(backup)
                finally:
                    backup.close()
                backup_path.chmod(0o600)
        self._db.execute("PRAGMA journal_mode=WAL")
        with self._transaction():
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 2, SCHEMA_VERSION):
                raise RuntimeError(f"Unsupported kernel schema version {version}.")
            statements = [
                "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY,token TEXT UNIQUE NOT NULL,token_hash TEXT UNIQUE NOT NULL,state TEXT NOT NULL,expires_at TEXT NOT NULL,body TEXT NOT NULL,binding TEXT,assets TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS submissions (id TEXT PRIMARY KEY,task_id TEXT NOT NULL REFERENCES tasks(id),submission_key TEXT NOT NULL,fingerprint TEXT NOT NULL,body TEXT NOT NULL,assets TEXT NOT NULL,UNIQUE(task_id,submission_key))",
                "CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY,task_id TEXT NOT NULL REFERENCES tasks(id),submission_id TEXT NOT NULL REFERENCES submissions(id),state TEXT NOT NULL,plan TEXT NOT NULL,receipt TEXT,created_at TEXT NOT NULL)",
            ]
            for statement in statements:
                self._db.execute(statement)
            self._db.execute(
                "INSERT OR IGNORE INTO settings VALUES ('owner_token',?)", (secrets.token_urlsafe(32),)
            )
            from .collaboration import migrate

            migrate(self._db)
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.owner_token = self._db.execute("SELECT value FROM settings WHERE key='owner_token'").fetchone()[
            0
        ]
        from .collaboration import Collaboration
        from .uploads import Uploads

        self.collaboration = Collaboration(self)
        self.uploads = Uploads(self)
        try:
            self.data_dir.chmod(0o700)
            self.db_path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def _transaction(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def close(self):
        with self._lock:
            self._db.close()

    def check_owner(self, token):
        return isinstance(token, str) and hmac.compare_digest(token, self.owner_token)

    def _adapter(self, kind, version):
        if not isinstance(kind, str) or type(version) is not int or version < 1:
            raise KernelError(
                "A registered kind and positive adapter_version are required.", "unknown_adapter"
            )
        try:
            adapter = self.registry.get(kind, version)
        except (KeyError, ValueError) as exc:
            raise KernelError(
                "This collaboration kind or adapter version is not registered.", "unknown_adapter"
            ) from exc
        if adapter is None:
            raise KernelError(
                "This collaboration kind or adapter version is not registered.", "unknown_adapter"
            )
        return adapter

    @staticmethod
    def _adapter_call(method, *args):
        try:
            return method(*args)
        except AdapterError as exc:
            raise KernelError(str(exc), exc.code, exc.status) from exc
        except ValueError as exc:
            raise KernelError(str(exc), "invalid_result") from exc

    def _row(self, task_id):
        row = self._db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise KernelError("Task not found.", "not_found", 404)
        return row

    def _guest_row(self, token):
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{40,64}", token):
            raise KernelError("This collaboration link is unavailable.", "not_found", 404)
        invitation = self._db.execute(
            "SELECT * FROM invitations WHERE token_hash=?", (_sha(token.encode()),)
        ).fetchone()
        if invitation is None:
            raise KernelError("This collaboration link is unavailable.", "not_found", 404)
        if invitation["state"] != "open":
            raise KernelError("This invitation has been closed.", "capability_closed", 410)
        if datetime.fromisoformat(invitation["expires_at"].replace("Z", "+00:00")) <= _now():
            raise KernelError("This invitation has expired.", "capability_expired", 410)
        row = dict(self._row(invitation["task_id"]))
        row.update(token=token, invitation_id=invitation["id"], invitation_label=invitation["label"])
        if row["state"] != "open":
            raise KernelError("This collaboration link has been closed.", "capability_closed", 410)
        if datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= _now():
            raise KernelError("This collaboration link has expired.", "capability_expired", 410)
        return row

    def _submission_row(self, task_id, sid):
        row = self._db.execute(
            "SELECT * FROM submissions WHERE task_id=? AND id=?", (task_id, sid)
        ).fetchone()
        if row is None:
            raise KernelError("Contribution not found.", "not_found", 404)
        return row

    def _operation_row(self, operation_id):
        row = self._db.execute("SELECT * FROM operations WHERE id=?", (operation_id,)).fetchone()
        if row is None:
            raise KernelError("Operation not found.", "not_found", 404)
        return row

    def _decode_assets(self, raw):
        if not isinstance(raw, dict) or len(raw) > 32:
            raise KernelError("assets must be an object containing at most 32 assets.")
        assets, total = {}, 0
        for asset_id, item in raw.items():
            _asset_id(asset_id)
            if not isinstance(item, dict) or set(item) != {"media_type", "data_base64"}:
                raise KernelError("Each asset requires only media_type and data_base64.")
            encoded = item["data_base64"]
            if not isinstance(encoded, str) or len(encoded) > ((MAX_ASSET_BYTES + 2) // 3) * 4:
                raise KernelError("Asset exceeds the size limit.", "asset_too_large", 413)
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise KernelError("Asset must contain valid base64 data.", "invalid_asset") from exc
            total += len(data)
            if total > MAX_ASSET_BYTES:
                raise KernelError("Combined assets exceed the 24 MiB limit.", "asset_too_large", 413)
            assets[asset_id] = Asset(data, _media_type(item["media_type"]))
        return assets

    def _save_assets(self, directory, assets):
        if not isinstance(assets, dict) or len(assets) > 32:
            raise KernelError("The adapter returned an invalid asset collection.")
        records, total = {}, 0
        for asset_id, asset in assets.items():
            _asset_id(asset_id)
            if not isinstance(asset, Asset) or not isinstance(asset.content, (bytes, Path)):
                raise KernelError("The adapter returned an invalid asset.")
            total += asset.size
            if total > MAX_ASSET_BYTES:
                raise KernelError("Combined assets exceed the 24 MiB limit.", "asset_too_large", 413)
            media_type = _media_type(asset.media_type)
            path = directory / (asset_id + ".bin")
            publisher.publish_new(path, asset.content)
            records[asset_id] = {
                "path": str(path),
                "media_type": media_type,
                "size": asset.size,
                "sha256": asset.sha256,
            }
        return records

    def _load_assets(self, records):
        assets = {}
        for asset_id, record in records.items():
            path = Path(record["path"])
            if path.is_symlink() or not path.is_file() or path.stat().st_size != record["size"]:
                raise KernelError("Stored asset integrity check failed.", "asset_integrity", 409)
            if publisher.digest(path) != record["sha256"]:
                raise KernelError("Stored asset integrity check failed.", "asset_integrity", 409)
            assets[asset_id] = Asset(path, record["media_type"])
        return assets

    def _asset_descriptors(self, records, route):
        return [
            {
                "id": key,
                **{name: record[name] for name in ("media_type", "size", "sha256")},
                "url": route + "/" + key,
            }
            for key, record in records.items()
        ]

    def _shared(self, row, *, owner=False):
        saved = json.loads(row["body"])
        fields = (
            "protocol_version",
            "id",
            "kind",
            "adapter_version",
            "title",
            "instructions",
            "context",
            "result_schema",
            "workspace",
            "created_at",
        )
        body = {key: saved[key] for key in fields}
        body.update(status=row["state"], expires_at=row["expires_at"])
        if (
            body["status"] == "open"
            and datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= _now()
        ):
            body["status"] = "expired"
        route = f"/api/v2/owner/tasks/{row['id']}/assets" if owner else f"/api/v2/guest/{row['token']}/assets"
        body["assets"] = self._asset_descriptors(json.loads(row["assets"]), route)
        if not owner:
            body["invitation_id"] = row.get("invitation_id")
            body["contributor"] = row.get("invitation_label", "")
        return body

    def _submission(self, row):
        body = json.loads(row["body"])
        body["assets"] = self._asset_descriptors(
            json.loads(row["assets"]), f"/api/v2/owner/tasks/{row['task_id']}/submissions/{row['id']}/assets"
        )
        return body

    def _owner(self, row):
        body = self._shared(row, owner=True)
        body["guest_url"] = self.public_url + "/c/" + row["token"]
        body["source_binding"] = json.loads(row["binding"]) if row["binding"] else None
        body["submissions"] = [
            self._submission(item)
            for item in self._db.execute(
                "SELECT * FROM submissions WHERE task_id=? ORDER BY rowid", (row["id"],)
            ).fetchall()
        ]
        body["submission_count"] = len(body["submissions"])
        body["invitations"] = self.collaboration.list_invitations(row["id"])
        binding = body["source_binding"]
        body["source"] = (
            {
                "path": binding.get("path", binding.get("session_path")),
                "version": binding.get("sha256", binding.get("base_sha256")),
            }
            if binding
            else None
        )
        return body

    def create_task(self, payload, binding=None):
        if not isinstance(payload, dict):
            raise KernelError("Task payload must be an object.")
        if "binding" in payload or "source_binding" in payload:
            raise KernelError(
                "Source bindings must be supplied through the local host interface.",
                "local_binding_only",
                403,
            )
        if set(payload) - {
            "kind",
            "adapter_version",
            "title",
            "instructions",
            "config",
            "assets",
            "expires_at",
        }:
            raise KernelError("Task payload contains unknown fields.")
        kind, version = payload.get("kind"), payload.get("adapter_version", 1)
        adapter = self._adapter(kind, version)
        title = _text(payload.get("title", ""), "title", 140, True)
        instructions = _text(payload.get("instructions", ""), "instructions", 4000)
        config = _object(payload.get("config", {}), "config")
        private = _object(binding, "binding", MAX_PRIVATE_BYTES) if binding is not None else None
        prepared = self._adapter_call(
            adapter.prepare, config, self._decode_assets(payload.get("assets", {})), private
        )
        context = _object(prepared.context, "context")
        result_schema = _object(prepared.result_schema, "result_schema")
        try:
            schema.check_schema(result_schema)
        except ValueError as exc:
            raise KernelError(str(exc), "invalid_schema") from exc
        workspace = _text(prepared.workspace, "workspace", 80, True)
        private = (
            _object(prepared.binding, "binding", MAX_PRIVATE_BYTES) if prepared.binding is not None else None
        )
        expiry = _now() + timedelta(days=7)
        if "expires_at" in payload:
            try:
                expiry = datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00"))
                if expiry.tzinfo is None or not _now() < expiry <= _now() + timedelta(days=30):
                    raise ValueError()
                expiry = expiry.astimezone(timezone.utc)
            except (ValueError, TypeError, AttributeError):
                raise KernelError("expires_at must be a timezone-aware date within 30 days.")
        task_id, token = str(uuid.uuid4()), secrets.token_urlsafe(32)
        body = {
            "id": task_id,
            "protocol_version": 2,
            "kind": kind,
            "adapter_version": version,
            "title": title,
            "instructions": instructions,
            "context": context,
            "result_schema": result_schema,
            "workspace": workspace,
            "created_at": _iso(),
        }
        with self._transaction():
            records = self._save_assets(self.data_dir / "tasks" / task_id / "context", prepared.assets)
            self._db.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
                (
                    task_id,
                    token,
                    _sha(token.encode()),
                    "open",
                    _iso(expiry),
                    _dump(body),
                    _dump(private) if private is not None else None,
                    _dump(records),
                ),
            )
            self.collaboration._insert_invitation(task_id, token, _iso(expiry))
        return self.get_task(task_id)

    def get_task(self, task_id):
        with self._lock:
            return self._owner(self._row(task_id))

    def list_tasks(self):
        with self._lock:
            return [
                self._owner(row)
                for row in self._db.execute("SELECT * FROM tasks ORDER BY rowid DESC").fetchall()
            ]

    def get_guest_task(self, token):
        with self._lock:
            return self._shared(self._guest_row(token))

    def revoke_task(self, task_id):
        with self._transaction():
            self._row(task_id)
            self._db.execute("UPDATE tasks SET state='revoked' WHERE id=?", (task_id,))
        return self.get_task(task_id)

    def task_asset(self, asset_id, *, task_id=None, token=None):
        with self._lock:
            row = self._guest_row(token) if token is not None else self._row(task_id)
            record = json.loads(row["assets"]).get(asset_id)
            if record is None:
                raise KernelError("Asset not found.", "not_found", 404)
            self._load_assets({asset_id: record})
            return Path(record["path"]), record["media_type"]

    def submission_asset(self, task_id, sid, asset_id):
        with self._lock:
            record = json.loads(self._submission_row(task_id, sid)["assets"]).get(asset_id)
            if record is None:
                raise KernelError("Asset not found.", "not_found", 404)
            self._load_assets({asset_id: record})
            return Path(record["path"]), record["media_type"]

    def submit(self, token, payload):
        if not isinstance(payload, dict):
            raise KernelError("Contribution must be an object.")
        if set(payload) - {"submission_key", "contributor", "note", "result", "assets"}:
            raise KernelError("Contribution contains unknown fields.")
        try:
            key = str(uuid.UUID(payload.get("submission_key", "")))
        except (ValueError, TypeError, AttributeError):
            raise KernelError("submission_key must be a UUID.")
        contributor = _text(payload.get("contributor", ""), "contributor", 100, True)
        note = _text(payload.get("note", ""), "note", 4000)
        result = _object(payload.get("result", {}), "result")
        assets = self.uploads.resolve(token, payload.get("assets", {}))
        with self._lock:
            task = self._guest_row(token)
            task_body = json.loads(task["body"])
        try:
            schema.validate(task_body["result_schema"], result)
        except ValueError as exc:
            raise KernelError(str(exc), "invalid_result") from exc
        adapter = self._adapter(task_body["kind"], task_body["adapter_version"])
        self._adapter_call(adapter.validate_result, task_body["context"], result, assets)
        descriptors = {
            key: {"sha256": value.sha256, "media_type": value.media_type} for key, value in assets.items()
        }
        fingerprint = _sha(
            _dump(
                {"contributor": contributor, "note": note, "result": result, "assets": descriptors}
            ).encode()
        )
        with self._transaction():
            # Recheck permission, quota and retry identity together after validation.
            task = self._guest_row(token)
            previous = self._db.execute(
                "SELECT * FROM submissions WHERE task_id=? AND submission_key=?", (task["id"], key)
            ).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint or json.loads(previous["body"]).get(
                    "invitation_id"
                ) not in (None, task["invitation_id"]):
                    raise KernelError(
                        "This submission key was already used for different content.",
                        "idempotency_conflict",
                        409,
                    )
                return {"id": previous["id"], "status": json.loads(previous["body"])["status"]}
            if (
                self._db.execute(
                    "SELECT COUNT(*) FROM submissions WHERE task_id=?", (task["id"],)
                ).fetchone()[0]
                >= MAX_SUBMISSIONS
            ):
                raise KernelError("This task has reached its contribution limit.", "submission_limit", 429)
            sid = str(uuid.uuid4())
            records = self._save_assets(self.data_dir / "tasks" / task["id"] / "submissions" / sid, assets)
            body = {
                "id": sid,
                "task_id": task["id"],
                "contributor": contributor,
                "note": note,
                "result": result,
                "created_at": _iso(),
                "status": "pending",
                "application": None,
                "invitation_id": task["invitation_id"],
            }
            self._db.execute(
                "INSERT INTO submissions VALUES (?,?,?,?,?,?)",
                (sid, task["id"], key, fingerprint, _dump(body), _dump(records)),
            )
        return {"id": sid, "status": "pending"}

    def _task_digest(self, row):
        return _sha(
            _dump(
                {
                    "body": json.loads(row["body"]),
                    "binding": json.loads(row["binding"]) if row["binding"] else None,
                    "assets": json.loads(row["assets"]),
                }
            ).encode()
        )

    def preview(self, task_id, sid, options=None):
        options = _object(options if options is not None else {}, "options")
        with self._lock:
            task, submission = self._row(task_id), self._submission_row(task_id, sid)
            body, sub = json.loads(task["body"]), json.loads(submission["body"])
            if sub["status"] != "pending":
                raise KernelError("This contribution has already been reviewed.", "review_conflict", 409)
            assets = self._load_assets(json.loads(submission["assets"]))
            self._load_assets(json.loads(task["assets"]))
        adapter = self._adapter(body["kind"], body["adapter_version"])
        operation_id = str(uuid.uuid4())
        change = self._adapter_call(
            adapter.plan,
            body["context"],
            json.loads(task["binding"]) if task["binding"] else None,
            sub["result"],
            assets,
            options,
            operation_id,
            self.data_dir / "exports" / task_id / sid / operation_id,
        )
        summary, checks, writes = self._stage_change(change, operation_id)
        plan = {
            "summary": summary,
            "options": options,
            "checks": checks,
            "writes": writes,
            "task_digest": self._task_digest(task),
            "submission_digest": submission["fingerprint"],
            "kind": body["kind"],
            "adapter_version": body["adapter_version"],
        }
        with self._transaction():
            if json.loads(self._submission_row(task_id, sid)["body"])["status"] != "pending":
                raise KernelError("This contribution has already been reviewed.", "review_conflict", 409)
            self._db.execute(
                "INSERT INTO operations VALUES (?,?,?,?,?,?,?)",
                (operation_id, task_id, sid, "prepared", _dump(plan), None, _iso()),
            )
        return self.get_operation(operation_id)

    def _stage_change(self, change, operation_id):
        summary = _object(change.summary, "summary")
        if (
            not isinstance(change.writes, list)
            or not 1 <= len(change.writes) <= 64
            or not isinstance(change.checks, list)
            or len(change.checks) > 64
        ):
            raise KernelError(
                "An adapter plan requires 1–64 writes and at most 64 source checks.", "invalid_plan"
            )
        checks, writes, paths, total = [], [], set(), 0
        for check in change.checks:
            path = Path(check.path).expanduser().resolve()
            if not isinstance(check.sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", check.sha256):
                raise KernelError("The adapter returned an invalid source digest.", "invalid_plan")
            checks.append({"path": str(path), "sha256": check.sha256})
        source_paths = {item["path"] for item in checks}
        for index, write in enumerate(change.writes):
            if not isinstance(write.data, (bytes, Path)) or not Path(write.path).is_absolute():
                raise KernelError("Planned outputs require absolute paths and bytes.", "invalid_plan")
            path = Path(write.path).resolve()
            if str(path) in paths or str(path) in source_paths:
                raise KernelError(
                    "Planned outputs must be distinct new files, never source files.", "invalid_plan"
                )
            paths.add(str(path))
            size = write.data.stat().st_size if isinstance(write.data, Path) else len(write.data)
            total += size
            if total > MAX_OUTPUT_BYTES:
                raise KernelError("Planned outputs exceed the 128 MiB limit.", "output_too_large", 413)
            stage = self.data_dir / "operations" / operation_id / "staged" / f"{index}.blob"
            publisher.publish_new(stage, write.data)
            writes.append(
                {
                    "path": str(path),
                    "stage_path": str(stage),
                    "sha256": publisher.digest(stage),
                    "size": size,
                    "media_type": _media_type(write.media_type),
                }
            )
        self._check_sources(checks)
        return summary, checks, writes

    def get_operation(self, operation_id):
        with self._lock:
            row = self._operation_row(operation_id)
            plan = json.loads(row["plan"])
            return {
                "id": row["id"],
                "task_id": row["task_id"],
                "submission_id": row["submission_id"],
                "status": row["state"],
                "summary": plan["summary"],
                "options": plan["options"],
                "outputs": [
                    {key: item[key] for key in ("path", "sha256", "size", "media_type")}
                    for item in plan["writes"]
                ],
                "members": self.collaboration.members(row),
                "created_at": row["created_at"],
                "receipt": json.loads(row["receipt"]) if row["receipt"] else None,
            }

    def review(self, task_id, sid, payload):
        if not isinstance(payload, dict) or payload.get("decision") not in ("accepted", "rejected"):
            raise KernelError("decision must be accepted or rejected.")
        if set(payload) - {"decision", "preview_id", "note"}:
            raise KernelError("Review can only select a decision, saved preview, and note.")
        decision, preview_id = payload["decision"], payload.get("preview_id")
        note = _text(payload.get("note", ""), "note", 4000)
        with self._transaction():
            self._row(task_id)
            row = self._submission_row(task_id, sid)
            body = json.loads(row["body"])
            if body["status"] != "pending":
                if (
                    body["status"] == decision
                    and body.get("review_note", "") == note
                    and (decision == "rejected" or body.get("preview_id") == preview_id)
                ):
                    return self._submission(row)
                raise KernelError("A reviewed contribution is immutable.", "review_conflict", 409)
            if decision == "accepted":
                if not isinstance(preview_id, str):
                    raise KernelError("Acceptance requires a saved preview_id.", "preview_required")
                operation = self._operation_row(preview_id)
                if len(self.collaboration.members(operation)) != 1:
                    raise KernelError("Accept the whole saved composition.", "preview_conflict", 409)
                if (
                    operation["task_id"] != task_id
                    or operation["submission_id"] != sid
                    or operation["state"] != "prepared"
                ):
                    raise KernelError(
                        "This preview cannot be used for this contribution.", "preview_conflict", 409
                    )
                changed = self._db.execute(
                    "UPDATE operations SET state='applying' WHERE id=? AND state='prepared'", (preview_id,)
                ).rowcount
                if changed != 1:
                    raise KernelError("This preview has already been used.", "preview_conflict", 409)
                body["preview_id"] = preview_id
                body["application"] = {"operation_id": preview_id, "status": "applying", "outputs": []}
            body.update(status=decision, review_note=note, reviewed_at=_iso())
            self._db.execute("UPDATE submissions SET body=? WHERE id=?", (_dump(body), sid))
        if decision == "accepted":
            self._apply(preview_id, recovery=False)
        with self._lock:
            return self._submission(self._submission_row(task_id, sid))

    @staticmethod
    def _check_sources(checks):
        for check in checks:
            path = Path(check["path"])
            try:
                matches = (
                    path.resolve() == path
                    and not path.is_symlink()
                    and path.is_file()
                    and publisher.digest(path) == check["sha256"]
                )
            except (OSError, RuntimeError):
                matches = False
            if not matches:
                raise KernelError(
                    "A source changed after the invitation or preview. The contribution is preserved.",
                    "source_conflict",
                    409,
                )

    @staticmethod
    def _matches(write):
        path = Path(write["path"])
        try:
            return (
                path.resolve() == path
                and not path.is_symlink()
                and path.is_file()
                and path.stat().st_size == write["size"]
                and publisher.digest(path) == write["sha256"]
            )
        except (OSError, RuntimeError):
            return False

    def _finish_operation(self, operation_id, status, *, error=None, error_code=None):
        operation = self._operation_row(operation_id)
        plan = json.loads(operation["plan"])
        outputs = [
            {
                **{key: write[key] for key in ("path", "sha256", "size", "media_type")},
                "published": self._matches(write),
            }
            for write in plan["writes"]
        ]
        receipt = {
            "operation_id": operation_id,
            "status": status,
            "outputs": outputs,
            "base_versions": [{"path": check["path"], "sha256": check["sha256"]} for check in plan["checks"]],
            "updated_at": _iso(),
        }
        if error:
            receipt.update(error=str(error)[:1500], error_code=error_code or "apply_failed")
        self._db.execute(
            "UPDATE operations SET state=?,receipt=? WHERE id=?", (status, _dump(receipt), operation_id)
        )
        for member in self.collaboration.members(operation):
            row = self._submission_row(member["task_id"], member["submission_id"])
            body = json.loads(row["body"])
            body["application"] = receipt
            self._db.execute("UPDATE submissions SET body=? WHERE id=?", (_dump(body), row["id"]))
        return receipt

    def _apply(self, operation_id, *, recovery):
        # The committed applying journal survives a crash in this second transaction.
        # Its write lock also prevents recovery racing a failed receipt update.
        with self._transaction():
            try:
                operation = self._operation_row(operation_id)
                if operation["state"] == "applied":
                    return json.loads(operation["receipt"])
                if operation["state"] != "applying":
                    raise KernelError("Operation is not approved for application.", "operation_conflict", 409)
                plan = json.loads(operation["plan"])
                for member in self.collaboration.members(operation):
                    task = self._row(member["task_id"])
                    submission = self._submission_row(member["task_id"], member["submission_id"])
                    if (
                        self._task_digest(task) != member["task_digest"]
                        or submission["fingerprint"] != member["submission_digest"]
                    ):
                        raise KernelError(
                            "The saved preview no longer matches its task or contribution.",
                            "preview_conflict",
                            409,
                        )
                    self._load_assets(json.loads(task["assets"]))
                    self._load_assets(json.loads(submission["assets"]))
                staged = []
                for write in plan["writes"]:
                    stage = Path(write["stage_path"])
                    if stage.is_symlink() or not stage.is_file() or stage.stat().st_size != write["size"]:
                        raise KernelError("Staged output integrity check failed.", "staging_integrity", 409)
                    if publisher.digest(stage) != write["sha256"]:
                        raise KernelError("Staged output integrity check failed.", "staging_integrity", 409)
                    staged.append(stage)
                self._check_sources(plan["checks"])
                if recovery and all(self._matches(write) for write in plan["writes"]):
                    return self._finish_operation(operation_id, "applied")
                for write, data in zip(plan["writes"], staged):
                    path = Path(write["path"])
                    if path.resolve() != path or path.is_symlink():
                        raise KernelError("A planned output location changed.", "output_conflict", 409)
                    if path.exists():
                        if recovery and self._matches(write):
                            continue
                        raise KernelError(
                            "A planned output already exists; it will not be overwritten.",
                            "output_conflict",
                            409,
                        )
                    self._check_sources(plan["checks"])
                    publisher.publish_new(path, data)
                self._check_sources(plan["checks"])
                if not all(self._matches(write) for write in plan["writes"]):
                    raise KernelError("Published output integrity check failed.", "output_integrity", 409)
                return self._finish_operation(operation_id, "applied")
            except KernelError as exc:
                return self._finish_operation(
                    operation_id,
                    "conflict" if exc.status == 409 else "failed",
                    error=str(exc),
                    error_code=exc.code,
                )
            except Exception:
                return self._finish_operation(
                    operation_id,
                    "failed",
                    error="File publication failed. Inspect the saved operation and outputs before recovery.",
                    error_code="publication_failed",
                )

    def recover(self, operation_id):
        with self._transaction():
            operation = self._operation_row(operation_id)
            body = json.loads(self._submission_row(operation["task_id"], operation["submission_id"])["body"])
            if body["status"] != "accepted" or body.get("preview_id") != operation_id:
                raise KernelError("Only an accepted operation can be recovered.", "operation_conflict", 409)
            if operation["state"] == "applied":
                return self.get_operation(operation_id)
            if operation["state"] not in ("applying", "conflict", "failed", "recovery_required"):
                raise KernelError("This operation cannot be recovered.", "operation_conflict", 409)
            self._db.execute("UPDATE operations SET state='applying' WHERE id=?", (operation_id,))
            body["application"] = {"operation_id": operation_id, "status": "applying", "outputs": []}
            self._db.execute(
                "UPDATE submissions SET body=? WHERE id=?", (_dump(body), operation["submission_id"])
            )
        self._apply(operation_id, recovery=True)
        return self.get_operation(operation_id)
