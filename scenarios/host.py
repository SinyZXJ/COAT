"""Run the real host. Crash injection belongs only to this isolated test entry."""

import json
import os
from pathlib import Path
from coat.kernel import publisher
from coat.cli import main

original = publisher.publish_new
fault = Path("/work/crash.json")


def publish(path, data):
    original(path, data)
    if fault.exists():
        target = json.loads(fault.read_text())["directory"]
        if str(path).startswith(target + "/") and ".COAT-" in str(path):
            fault.unlink()
            os._exit(23)


publisher.publish_new = publish
raise SystemExit(
    main(
        [
            "start",
            "/work",
            "--data-dir",
            "/work/state",
            "--port",
            "8765",
            "--guest-port",
            "8766",
            "--no-browser",
            "--lan",
            "--lan-url",
            "https://proxy:8443",
        ]
    )
)
