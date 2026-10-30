"""Resume a multi-chunk asset across separate client connections."""

import hashlib
import json
from pathlib import Path
import ssl
import sys
import uuid
import wave
from coat.client import Client

spec = json.load(sys.stdin)
path = Path("/tmp/long-take.wav")
with wave.open(str(path), "wb") as wav:
    wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
    wav.writeframes(b"\x00\x10" * (48000 * 12))
context = ssl.create_default_context(cafile="/tls/ca.crt") if Path("/tls/ca.crt").is_file() else True
ident = str(uuid.uuid4())
sha = hashlib.sha256(path.read_bytes()).hexdigest()
with Client(spec["url"], verify=context) as first:
    first.request(
        "POST",
        "/uploads",
        json={"id": ident, "size": path.stat().st_size, "sha256": sha, "media_type": "audio/wav"},
    )
    with path.open("rb") as stream:
        first.request(
            "PUT",
            "/uploads/" + ident,
            content=stream.read(1024 * 1024),
            headers={"Content-Type": "application/octet-stream", "Upload-Offset": "0"},
        )
with Client(spec["url"], verify=context) as resumed:
    state = resumed.request("GET", "/uploads/" + ident)
    assert state["offset"] == 1024 * 1024 and state["offset"] < state["size"]
    asset = resumed.upload(path, "audio/wav", upload_id=ident)
    receipt = resumed.submit(
        {"take": "take.wav"}, "Resumed musician", key=str(uuid.uuid4()), assets={"take.wav": asset}
    )
print(
    json.dumps({"receipt": receipt, "sha256": sha, "resumed_from": state["offset"], "bytes": state["size"]})
)
