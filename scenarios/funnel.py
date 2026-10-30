"""Verify an enabled Funnel using public DNS and guests outside the tailnet.

Run against a COAT host serving only synthetic fixtures. Requires Docker and the
scenarios image; it never installs Tailscale or a test CA in participant containers.
"""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import uuid
import wave
import xml.etree.ElementTree as ET

import httpx

ROOT = Path(__file__).resolve().parents[1]


def participant(image, module, spec):
    completed = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "bridge",
            "--dns",
            "1.1.1.1",
            "--dns",
            "8.8.8.8",
            "-i",
            image,
            "python",
            "-m",
            module,
        ],
        input=json.dumps(spec),
        text=True,
        capture_output=True,
        timeout=180,
    )
    if completed.returncode:
        detail = re.sub(r"/(?:c|api/v2/guest)/[A-Za-z0-9_-]+", "/<invitation>", completed.stderr)
        raise RuntimeError(detail[-4000:])
    return json.loads(completed.stdout)


def run(state_dir, image):
    runtime = json.loads((state_dir / "runtime.json").read_text())
    with closing(sqlite3.connect(state_dir / "kernel.sqlite3")) as db:
        token = db.execute("SELECT value FROM settings WHERE key='owner_token'").fetchone()[0]
    ident = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    folder = Path(runtime["root"]) / ("funnel-" + ident)
    folder.mkdir()
    evidence = ROOT / ".coat/funnel" / ident
    evidence.mkdir(parents=True)
    report = {"date": datetime.now(timezone.utc).isoformat(), "status": "running", "checks": {}}
    created = []
    with httpx.Client(
        base_url=runtime["owner_url"] + "/api/v2/owner/",
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
        timeout=60,
    ) as owner:

        def call(route, value=None):
            response = owner.get(route) if value is None else owner.post(route, json=value)
            response.raise_for_status()
            return response.json()

        connection = call("connection")
        assert connection["status"] == "ready" and connection["mode"] == "remote", connection["message"]

        def task(path, title, scope, **extra):
            value = call("sources/tasks", {"path": str(path), "title": title, "scope": scope, **extra})
            created.append(value["id"])
            return value

        def actor(value, name, **extra):
            spec = {"url": value["guest_url"], "kind": value["kind"], "name": name, "public": True, **extra}
            result = participant(image, "scenarios.actor", spec)
            (evidence / (name.lower() + ".png")).write_bytes(base64.b64decode(result.pop("screenshot")))
            return result

        def accept(values):
            selections = []
            for value in values:
                submissions = call("tasks/" + value["id"])["submissions"]
                assert len(submissions) == 1, "A retry duplicated the contribution."
                selections.append({"task_id": value["id"], "submission_id": submissions[0]["id"]})
            plan = call("compositions", {"selections": selections})
            result = call("operations/" + plan["id"] + "/accept", {})
            assert result["status"] == "applied"
            for output in result["outputs"]:
                assert hashlib.sha256(Path(output["path"]).read_bytes()).hexdigest() == output["sha256"]
            before = {o["path"]: Path(o["path"]).stat().st_mtime_ns for o in result["outputs"]}
            call("operations/" + plan["id"] + "/accept", {})
            assert before == {p: Path(p).stat().st_mtime_ns for p in before}
            return result

        try:
            article = folder / "article.md"
            original = "PRIVATE_SENTINEL\r\nA draft opening.\r\n另一段🌱\r\nKeep this footer."
            article.write_bytes(original.encode())
            old = ["A draft opening.", "另一段🌱"]
            new = ["An idea grows when we build it together.", "通过公网一起完成的段落🌳"]
            passages = [
                task(
                    article, "A shared idea", {"start": original.index(s), "end": original.index(s) + len(s)}
                )
                for s in old
            ]
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(
                        actor, passages[0], "Maya", result={"replacement": new[0]}, offline_submit=True
                    ),
                    pool.submit(
                        actor, passages[1], "Blair", result={"replacement": new[1]}, retry_after_commit=True
                    ),
                ]
                browsers = [future.result() for future in futures]
            assert browsers[0]["offline_queue"] and browsers[1]["lost_submission_response"]
            output = accept(passages)
            expected = original.replace(old[0], new[0]).replace(old[1], new[1])
            assert Path(output["outputs"][0]["path"]).read_bytes() == expected.encode()
            assert article.read_bytes() == original.encode()
            report["checks"]["two_browser_text"] = {
                "status": "passed",
                "participants": browsers,
                "unique_submissions": 2,
                "outside_bytes": "preserved",
            }
            print(
                "Public text: two browsers, offline queue, lost response and combined return passed.",
                flush=True,
            )

            session = folder / "song.sesx"
            shutil.copyfile(ROOT / "scenarios/fixtures/session.sesx", session)
            session_bytes = session.read_bytes()
            guide = folder / "guide.wav"
            with wave.open(str(guide), "wb") as audio:
                audio.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                audio.writeframes(b"\x00\x08" * (48000 * 12))
            config = {"bpm": 120, "bars": 6, "beats_per_bar": 4, "count_in_bars": 0}
            takes = [
                task(session, "Remote vocal", {"start_seconds": start}, config=config, guide_path=str(guide))
                for start in (2, 6)
            ]
            browser = actor(takes[0], "Alex")
            resumed = participant(image, "scenarios.probe_guest", {"url": takes[1]["guest_url"]})
            output = accept(takes)
            returned = next(Path(o["path"]) for o in output["outputs"] if o["media_type"] != "audio/wav")
            tree = ET.parse(returned)
            old_tracks = ET.fromstring(session_bytes).findall("./session/tracks/audioTrack")
            tracks = tree.findall("./session/tracks/audioTrack")
            assert len(tracks) == len(old_tracks) + 2
            assert [ET.tostring(t) for t in old_tracks] == [ET.tostring(t) for t in tracks[: len(old_tracks)]]
            lookup = {f.attrib["id"]: f for f in tree.findall("./files/file")}
            delivered = []
            for start, track in zip((2, 6), tracks[len(old_tracks) :]):
                clip = track.find("audioClip")
                assert int(clip.attrib["startPoint"]) == start * 48000
                path = returned.parent / lookup[clip.attrib["fileID"]].attrib["relativePath"]
                with wave.open(str(path), "rb") as audio:
                    assert audio.getframerate() == 48000 and audio.getnchannels() == 1
                    assert audio.getnframes() == 48000 * 12
                delivered.append(path)
            assert hashlib.sha256(delivered[1].read_bytes()).hexdigest() == resumed["sha256"]
            assert session.read_bytes() == session_bytes
            report["checks"]["recording_and_resume"] = {
                "status": "passed",
                "browser": browser,
                "takes": 2,
                "seconds_per_take": 12,
                "resumed_from": resumed["resumed_from"],
                "bytes": resumed["bytes"],
                "returned_digest_matches": True,
            }
            print(
                "Public audio: browser recording, multi-chunk resume and combined session return passed.",
                flush=True,
            )
            report.update(
                status="passed",
                topology="One Linux host; guests in separate Docker bridge containers, no Tailscale or private CA, public DNS and Funnel HTTPS",
                native_audition=False,
                physical_microphone=False,
            )
        except Exception:
            report["status"] = "failed"
            raise
        finally:
            for task_id in created:
                call("tasks/" + task_id + "/revoke", {})
            report["test_invitations"] = "closed"
            (evidence / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
            print("Evidence: " + str(evidence), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--state", type=Path, required=True, help="State directory of an already running synthetic COAT host"
    )
    parser.add_argument("--image", default="coat-scenarios:local")
    args = parser.parse_args()
    run(args.state.resolve(), args.image)
