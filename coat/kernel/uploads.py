"""Resumable, invitation-scoped binary uploads with a committed byte offset."""

import os
import re
import uuid

from coat.contracts import Asset
from . import KernelError, MAX_ASSET_BYTES, _iso, _media_type
from .publisher import digest

CHUNK_BYTES = 1024 * 1024


class Uploads:
    def __init__(self, kernel):
        self.kernel = kernel

    def _row(self, token, ident):
        task = self.kernel._guest_row(token)
        row = self.kernel._db.execute(
            "SELECT * FROM uploads WHERE id=? AND invitation_id=?", (ident, task["invitation_id"])
        ).fetchone()
        if row is None:
            raise KernelError("Upload not found.", "not_found", 404)
        return row

    def path(self, ident):
        return self.kernel.data_dir / "uploads" / (str(uuid.UUID(ident)) + ".blob")

    @staticmethod
    def describe(row):
        return {k: row[k] for k in ("id", "size", "sha256", "offset", "state", "media_type")} | {
            "chunk_size": CHUNK_BYTES
        }

    def create(self, token, body):
        if not isinstance(body, dict) or set(body) != {"id", "size", "sha256", "media_type"}:
            raise KernelError("Upload requires id, size, sha256 and media_type.")
        try:
            ident = str(uuid.UUID(body["id"]))
        except (ValueError, TypeError, AttributeError):
            raise KernelError("Upload id must be a UUID.")
        size, sha = body["size"], body["sha256"]
        if type(size) is not int or not 0 < size <= MAX_ASSET_BYTES:
            raise KernelError("Files must be between 1 byte and 24 MiB.", "asset_too_large", 413)
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise KernelError("Provide the file SHA-256.")
        media = _media_type(body["media_type"])
        k = self.kernel
        with k._transaction():
            task = k._guest_row(token)
            old = k._db.execute("SELECT * FROM uploads WHERE id=?", (ident,)).fetchone()
            if old:
                if (old["invitation_id"], old["size"], old["sha256"], old["media_type"]) != (
                    task["invitation_id"],
                    size,
                    sha,
                    media,
                ):
                    raise KernelError(
                        "Upload id already identifies another file.", "idempotency_conflict", 409
                    )
                return self.describe(old)
            used = k._db.execute(
                "SELECT COALESCE(SUM(size),0) FROM uploads WHERE invitation_id=?", (task["invitation_id"],)
            ).fetchone()[0]
            if used + size > MAX_ASSET_BYTES * 20:
                raise KernelError("This invitation has reached its upload allowance.", "upload_limit", 429)
            path = self.path(ident)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                # A crash before the row committed may leave this unclaimed UUID behind.
                if path.is_symlink() or not path.is_file():
                    raise KernelError("Upload storage is unavailable.", "upload_conflict", 409)
                path.unlink()
            path.touch(exist_ok=False)
            k._db.execute(
                "INSERT INTO uploads VALUES (?,?,?,?,?,0,'uploading',?)",
                (ident, task["invitation_id"], media, size, sha, _iso()),
            )
            return self.describe(self._row(token, ident))

    def status(self, token, ident):
        with self.kernel._lock:
            return self.describe(self._row(token, ident))

    def put(self, token, ident, offset, chunk):
        if (
            type(offset) is not int
            or offset < 0
            or not isinstance(chunk, bytes)
            or not 0 < len(chunk) <= CHUNK_BYTES
        ):
            raise KernelError("Send one nonempty upload chunk of at most 1 MiB.")
        with self.kernel._transaction():
            row = self._row(token, ident)
            if offset + len(chunk) > row["size"]:
                raise KernelError("Chunk exceeds the declared file size.", "upload_conflict", 409)
            with self.path(ident).open("r+b") as stream:
                if offset < row["offset"]:
                    stream.seek(offset)
                    if offset + len(chunk) <= row["offset"] and stream.read(len(chunk)) == chunk:
                        return self.describe(row)
                    raise KernelError("Chunk conflicts with saved bytes.", "upload_conflict", 409)
                if row["state"] != "uploading" or offset != row["offset"]:
                    raise KernelError("Resume at the saved upload offset.", "upload_conflict", 409)
                stream.truncate(offset)
                stream.seek(offset)
                stream.write(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            self.kernel._db.execute("UPDATE uploads SET offset=? WHERE id=?", (offset + len(chunk), ident))
            return self.describe(self._row(token, ident))

    def finish(self, token, ident):
        with self.kernel._transaction():
            row = self._row(token, ident)
            path = self.path(ident)
            if row["offset"] != row["size"] or path.stat().st_size != row["size"]:
                raise KernelError("The upload is incomplete.", "upload_incomplete", 409)
            if digest(path) != row["sha256"]:
                raise KernelError("The upload checksum does not match.", "asset_integrity", 409)
            self.kernel._db.execute("UPDATE uploads SET state='ready' WHERE id=?", (ident,))
            return self.describe(self._row(token, ident))

    def prune(self):
        """Release upload staging after its invitation closes; submissions own their copies."""
        with self.kernel._transaction():
            rows = self.kernel._db.execute(
                "SELECT u.id FROM uploads u JOIN invitations i ON i.id=u.invitation_id "
                "JOIN tasks t ON t.id=i.task_id "
                "WHERE i.state!='open' OR t.state!='open' OR i.expires_at<=? OR t.expires_at<=?",
                (_iso(), _iso()),
            ).fetchall()
            for row in rows:
                self.path(row["id"]).unlink(missing_ok=True)
                self.kernel._db.execute("DELETE FROM uploads WHERE id=?", (row["id"],))
        return len(rows)

    def resolve(self, token, raw):
        if not isinstance(raw, dict) or len(raw) > 32:
            raise KernelError("Provide at most 32 assets.")
        result = {}
        with self.kernel._lock:
            self.kernel._guest_row(token)
            for name, value in raw.items():
                if isinstance(value, dict) and set(value) == {"upload_id"}:
                    row = self._row(token, value["upload_id"])
                    if row["state"] != "ready":
                        raise KernelError(
                            "Finish uploading the file before submitting.", "upload_incomplete", 409
                        )
                    path = self.path(row["id"])
                    if (
                        not path.is_file()
                        or path.stat().st_size != row["size"]
                        or digest(path) != row["sha256"]
                    ):
                        raise KernelError("Uploaded asset integrity check failed.", "asset_integrity", 409)
                    result[name] = Asset(path, row["media_type"])
                else:
                    result.update(self.kernel._decode_assets({name: value}))
        if sum(a.size for a in result.values()) > MAX_ASSET_BYTES:
            raise KernelError("Combined assets exceed 24 MiB.", "asset_too_large", 413)
        return result
