"""Remote contributor client. It has no access to host files or owner decisions."""

import hashlib
from pathlib import Path
import uuid
from urllib.parse import urlsplit
import httpx


class Client:
    def __init__(self, invitation, *, verify=True, timeout=60):
        url = urlsplit(invitation)
        if url.scheme not in ("http", "https") or not url.netloc or not url.path.startswith("/c/"):
            raise ValueError("Use a COAT invitation URL.")
        self.token = url.path.removeprefix("/c/")
        self.http = httpx.Client(
            base_url=f"{url.scheme}://{url.netloc}", verify=verify, timeout=timeout, trust_env=False
        )
        self.base = "/api/v2/guest/" + self.token

    def close(self):
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def request(self, method, path="", **kwargs):
        response = self.http.request(method, self.base + path, **kwargs)
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = {"error": response.reason_phrase}
            raise RuntimeError(f"{response.status_code}: {detail.get('error', 'Request failed')}")
        return response.json()

    def task(self):
        return self.request("GET")

    def receipts(self):
        return self.request("GET", "/receipts")["receipts"]

    def upload(self, path, media_type, *, upload_id):
        path = Path(path)
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                sha.update(chunk)
        state = self.request(
            "POST",
            "/uploads",
            json={
                "id": str(uuid.UUID(upload_id)),
                "size": path.stat().st_size,
                "sha256": sha.hexdigest(),
                "media_type": media_type,
            },
        )
        with path.open("rb") as stream:
            stream.seek(state["offset"])
            while chunk := stream.read(state["chunk_size"]):
                state = self.request(
                    "PUT",
                    "/uploads/" + upload_id,
                    content=chunk,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Upload-Offset": str(state["offset"]),
                    },
                )
        self.request("POST", "/uploads/" + upload_id + "/complete", json={})
        return {"upload_id": upload_id}

    def submit(self, result, contributor, *, key, assets=None, note=""):
        return self.request(
            "POST",
            "/submissions",
            json={
                "submission_key": str(uuid.UUID(key)),
                "contributor": contributor,
                "note": note,
                "result": result,
                "assets": assets or {},
            },
        )
