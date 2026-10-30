"""Additional distribution-path checks after the full scenario matrix."""

import base64
import hashlib
import json
import shutil
import uuid
import wave
from .run import ROOT, WORK, COMPOSE, command, owner, wait_owner, container_path, local_path


def main():
    wait_owner()
    folder = WORK / "probes"
    folder.mkdir(exist_ok=True)
    command(
        COMPOSE
        + [
            "exec",
            "-T",
            "proxy",
            "python",
            "-c",
            'import pathlib; pathlib.Path(\'/tmp/profile.json\').write_text(\'{"id":"probes","mode":"normal"}\')',
        ]
    )
    owner("connection", {"mode": "custom", "url": "https://proxy:8443"})
    session = folder / "song.sesx"
    shutil.copyfile(ROOT / "scenarios/fixtures/session.sesx", session)
    guide = folder / "guide.wav"
    with wave.open(str(guide), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x08" * (48000 * 12))
    task = owner(
        "sources/tasks",
        {
            "path": container_path(session),
            "scope": {"start_seconds": 2},
            "title": "Resumable recording",
            "guide_path": container_path(guide),
            "config": {"bpm": 120, "bars": 6, "beats_per_bar": 4, "count_in_bars": 0},
        },
    )
    data = json.loads(
        command(
            COMPOSE + ["exec", "-T", "guest_b", "python", "-m", "scenarios.probe_guest"],
            data={"url": task["guest_url"]},
        )
    )
    plan = owner(
        "compositions", {"selections": [{"task_id": task["id"], "submission_id": data["receipt"]["id"]}]}
    )
    result = owner("operations/" + plan["id"] + "/accept", {})
    assert result["status"] == "applied"
    take = next(o for o in result["outputs"] if o["media_type"] == "audio/wav")
    assert hashlib.sha256(local_path(take["path"]).read_bytes()).hexdigest() == data["sha256"]
    source = folder / "lan.txt"
    source.write_text("A LAN draft\nUnshared notes\n")
    owner("connection", {"mode": "lan", "url": "http://owner:8766"})
    try:
        task = owner(
            "sources/tasks",
            {"path": container_path(source), "scope": {"start": 0, "end": 11}, "title": "Across the room"},
        )
        spec = {
            "url": task["guest_url"],
            "kind": "text.replace",
            "name": "Blair",
            "result": {"replacement": "A shared LAN result"},
            "key": str(uuid.uuid4()),
        }
        actor = json.loads(
            command(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "coat-evaluation_back",
                    "-i",
                    "coat-scenarios:local",
                    "python",
                    "-m",
                    "scenarios.actor",
                ],
                data=spec,
            )
        )
        (folder / "lan-browser.png").write_bytes(base64.b64decode(actor.pop("screenshot")))
        submission = owner("tasks/" + task["id"])["submissions"][0]
        plan = owner(
            "compositions", {"selections": [{"task_id": task["id"], "submission_id": submission["id"]}]}
        )
        result = owner("operations/" + plan["id"] + "/accept", {})
        assert local_path(result["outputs"][0]["path"]).read_text() == "A shared LAN result\nUnshared notes\n"
    finally:
        owner("connection", {"mode": "custom", "url": "https://proxy:8443"})
    report = {
        "large_upload": {
            "status": "passed",
            "bytes": data["bytes"],
            "resumed_from": data["resumed_from"],
            "delivered_sha256": data["sha256"],
        },
        "lan_http_browser": {
            "status": "passed",
            "topology": "separate participant container, shared LAN network, no TLS",
        },
    }
    (folder / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
