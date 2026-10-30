"""The owner acts through its local HTTP interface, inside its own container."""

from contextlib import closing
import json
import sqlite3
import sys
import httpx

body = json.load(sys.stdin)
with closing(sqlite3.connect("/work/state/kernel.sqlite3")) as db:
    token = db.execute("SELECT value FROM settings WHERE key='owner_token'").fetchone()[0]
with httpx.Client(
    base_url="http://127.0.0.1:8765",
    trust_env=False,
    timeout=90,
    headers={"Authorization": "Bearer " + token},
) as client:
    response = client.request(
        body.get("method", "GET"), "/api/v2/owner/" + body["route"], json=body.get("body")
    )
    if response.is_error:
        raise RuntimeError(str(response.status_code) + ": " + response.text)
    print(json.dumps(response.json()))
