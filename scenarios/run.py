"""Run 10 workflows × 4 network/recovery profiles × 3 repetitions."""

from __future__ import annotations
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path
import shutil
import struct
import subprocess
import time
import uuid
import wave
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".coat/simulation"
COMPOSE = ["docker", "compose", "-p", "coat-evaluation", "-f", str(ROOT / "scenarios/compose.yaml")]


def command(args, *, data=None, timeout=150):
    result = subprocess.run(
        args,
        input=json.dumps(data) if data is not None else None,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-4000:])
    return result.stdout


def owner(route, body=None, method=None):
    return json.loads(
        command(
            COMPOSE + ["exec", "-T", "owner", "python", "-m", "scenarios.owner"],
            data={"route": route, "body": body, "method": method or ("POST" if body is not None else "GET")},
        )
    )


def wait_owner():
    until = time.monotonic() + 75
    while time.monotonic() < until:
        try:
            owner("adapters")
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError("Owner did not become ready.")


def wav_file(path, frequency=220):
    with wave.open(str(path), "wb") as handle:
        handle.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        handle.writeframes(
            b"".join(
                struct.pack("<h", round(3000 * math.sin(2 * math.pi * frequency * i / 48000)))
                for i in range(38400)
            )
        )


def fixtures(number, folder):
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / "source.txt"
    actors = []
    title = ""
    if number in (1, 2):
        title = "Remote vocal" if number == 1 else "Ensemble recording"
        source = folder / "session.sesx"
        shutil.copyfile(ROOT / "scenarios/fixtures/session.sesx", source)
        guide = folder / "guide.wav"
        wav_file(guide)
        for i in range(1 if number == 1 else 3):
            actors.append(
                {
                    "scope": {"start_seconds": 2 + i},
                    "config": {"bpm": 300, "bars": 1, "beats_per_bar": 4, "count_in_bars": 0},
                    "guide_path": str(guide),
                    "frequency": 440 + 220 * i,
                    "options": {"alignment_offset_ms": 50 if i == 0 else 0},
                }
            )
    elif number == 3:
        title = "Shared article"
        source.write_bytes("PRIVATE_SENTINEL\r\n第一段🌱\r\nSecond paragraph.\r\nFooter unchanged.".encode())
        text = source.read_bytes().decode()
        for old, new in [
            ("第一段🌱", "共同完成的第一段🌳"),
            ("Second paragraph.", "A revised second paragraph."),
        ]:
            start = text.index(old)
            actors.append(
                {"scope": {"start": start, "end": start + len(old)}, "result": {"replacement": new}}
            )
    elif number == 4:
        title = "Scoped code repair"
        source = folder / "calculation.py"
        source.write_text("# PRIVATE_SENTINEL\ndef add(a, b):\n    return a - b\n\nUNCHANGED = 42\n")
        text = source.read_text()
        start = text.index("def add")
        end = text.index("\n\n")
        actors = [
            {
                "scope": {"start": start, "end": end},
                "result": {"replacement": "def add(a, b):\n    return a + b"},
            }
        ]
    elif number in (5, 6, 10):
        source = folder / "source.json"
        if number == 5:
            title = "Localization"
            value = {
                "private": "PRIVATE_SENTINEL",
                "en": {"title": "Hello"},
                "zh": {"title": "你好"},
                "ja": {"title": "こんにちは"},
            }
            changes = [("/en/title", "Welcome"), ("/zh/title", "欢迎"), ("/ja/title", "ようこそ")]
        elif number == 6:
            title = "Scene graph review"
            value = {
                "private": "PRIVATE_SENTINEL",
                "nodes": {"door": {"label": "door_01", "passable": False, "xyz": [1, 2, 3]}},
                "edges": [["room", "door"]],
            }
            changes = [("/nodes/door/label", "Garden entrance"), ("/nodes/door/passable", True)]
        else:
            title = "Human and agent configuration review"
            value = {
                "private": "PRIVATE_SENTINEL",
                "experiment": {"name": "Draft", "seed": 0, "enabled": False},
            }
            changes = [("/experiment/name", "Reviewed study"), ("/experiment/seed", 42)]
        source.write_text(json.dumps(value, ensure_ascii=False))
        actors = [
            {
                "scope": {"pointers": [path]},
                "result": {"values": {path: value}},
                "agent": number == 10 and index == 1,
            }
            for index, (path, value) in enumerate(changes)
        ]
    elif number == 7:
        title = "Experiment data review"
        source = folder / "measurements.csv"
        source.write_text("id,temperature,note\na,21.5,PRIVATE_SENTINEL\nb,23.0,unchanged\n")
        actors = [
            {
                "scope": {"cells": [[0, 1]]},
                "config": {"numeric": ["0:1"]},
                "result": {"values": {"0:1": 22.25}},
            },
            {
                "scope": {"cells": [[1, 1]]},
                "config": {"numeric": ["1:1"]},
                "result": {"values": {"1:1": 24.5}},
            },
        ]
    elif number == 8:
        title = "Subtitle translation"
        source = folder / "captions.srt"
        source.write_bytes(
            b"1\r\n00:00:01,000 --> 00:00:02,500\r\nHello\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nGoodbye\r\n\r\n3\r\n00:00:05,000 --> 00:00:06,000\r\nPRIVATE_SENTINEL\r\n"
        )
        actors = [
            {"scope": {"cue_ids": ["1"]}, "result": {"values": {"1": "你好"}}},
            {"scope": {"cue_ids": ["2"]}, "result": {"values": {"2": "再见"}}},
        ]
    elif number == 9:
        title = "Design review"
        source = folder / "design.png"
        image = Image.new("RGB", (640, 400), "#edeedf")
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 40, 260, 170), fill="#65836e")
        draw.rectangle((340, 220, 590, 350), fill="#bf9a68")
        image.save(source)
        actors = [
            {
                "scope": {},
                "result": {
                    "annotations": [
                        {"x": 40, "y": 40, "width": 220, "height": 130, "label": "Align this card"}
                    ]
                },
            },
            {
                "scope": {},
                "result": {
                    "annotations": [
                        {"x": 340, "y": 220, "width": 250, "height": 130, "label": "Improve button contrast"}
                    ]
                },
            },
        ]
    kind = {
        1: "audio.record",
        2: "audio.record",
        3: "text.replace",
        4: "text.replace",
        5: "json.fields",
        6: "json.fields",
        7: "csv.cells",
        8: "subtitle.cues",
        9: "image.annotate",
        10: "json.fields",
    }[number]
    for index, a in enumerate(actors):
        a.update(kind=kind, name=["Alex", "Blair", "Casey"][index], key=str(uuid.uuid4()))
    return {
        "number": number,
        "title": title,
        "source": source,
        "actors": actors,
        "original": source.read_bytes(),
    }


def local_path(path):
    return WORK / Path(path).relative_to("/work")


def container_path(path):
    return "/work/" + str(Path(path).relative_to(WORK))


def verify(case, operation):
    if operation["status"] != "applied":
        raise AssertionError("Delivery did not finish: " + json.dumps(operation))
    if case["source"].read_bytes() != case["original"]:
        raise AssertionError("Original source was changed.")
    files = [local_path(o["path"]) for o in operation["outputs"]]
    for item, path in zip(operation["outputs"], files):
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise AssertionError("Output digest mismatch.")
    n = case["number"]
    if n in (1, 2):
        output = next(p for p in files if p.suffix == ".sesx")
        tree = ET.parse(output)
        original = ET.fromstring(case["original"])
        old_tracks = original.findall("./session/tracks/audioTrack")
        tracks = tree.findall("./session/tracks/audioTrack")
        assert len(tracks) == len(old_tracks) + len(case["actors"])
        for old, new in zip(old_tracks, tracks):
            assert ET.tostring(old) == ET.tostring(new)
        lookup = {f.attrib["id"]: f for f in tree.findall("./files/file")}
        for index, track in enumerate(tracks[len(old_tracks) :]):
            clip = track.find("audioClip")
            actor = case["actors"][index]
            position = round(
                (actor["scope"]["start_seconds"] - actor["options"].get("alignment_offset_ms", 0) / 1000)
                * 48000
            )
            assert int(clip.attrib["startPoint"]) == position
            path = output.parent / lookup[clip.attrib["fileID"]].attrib["relativePath"]
            with wave.open(str(path), "rb") as audio:
                assert audio.getframerate() == 48000 and audio.getnchannels() == 1
                assert abs(audio.getnframes() - 38400) <= 1
                samples = struct.unpack("<" + "h" * audio.getnframes(), audio.readframes(audio.getnframes()))
                assert max(abs(v) for v in samples) > 100
    elif n in (3, 4):
        text = case["original"].decode()
        for a in sorted(case["actors"], key=lambda a: a["scope"]["start"], reverse=True):
            s = a["scope"]
            text = text[: s["start"]] + a["result"]["replacement"] + text[s["end"] :]
        assert files[0].read_bytes() == text.encode()
        if n == 4:
            namespace = {}
            exec(compile(text, str(files[0]), "exec"), namespace)
            assert namespace["add"](12, 8) == 20 and namespace["UNCHANGED"] == 42
    elif n in (5, 6, 10):
        expected = json.loads(case["original"])
        for a in case["actors"]:
            for pointer, value in a["result"]["values"].items():
                keys = [k.replace("~1", "/").replace("~0", "~") for k in pointer[1:].split("/")]
                target = expected
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
        assert json.loads(files[0].read_text()) == expected
    elif n == 7:
        rows = list(csv.reader(io.StringIO(files[0].read_text())))
        assert rows == [
            ["id", "temperature", "note"],
            ["a", "22.25", "PRIVATE_SENTINEL"],
            ["b", "24.5", "unchanged"],
        ]
    elif n == 8:
        expected = case["original"].replace(b"Hello", "你好".encode()).replace(b"Goodbye", "再见".encode())
        assert files[0].read_bytes() == expected
    elif n == 9:
        document = json.loads(files[0].read_text())
        assert document["image_sha256"] == hashlib.sha256(case["original"]).hexdigest()
        assert len(document["annotations"]) == 2
        for actual, a in zip(document["annotations"], case["actors"]):
            assert all(actual[k] == v for k, v in a["result"]["annotations"][0].items())
            assert actual["contributor"] == a["name"]
    return [str(p.relative_to(ROOT)) for p in files]


def run_case(number, profile, repetition):
    ident = f"{profile}-{repetition}-{number:02d}"
    folder = WORK / "cases" / ident
    case = fixtures(number, folder)
    command(
        COMPOSE
        + [
            "exec",
            "-T",
            "proxy",
            "python",
            "-c",
            "import json,sys,pathlib; pathlib.Path('/tmp/profile.json').write_text(json.dumps(json.load(sys.stdin)))",
        ],
        data={"id": ident, "mode": profile},
    )
    started = time.monotonic()
    created = []
    for a in case["actors"]:
        body = {
            "path": container_path(case["source"]),
            "scope": a["scope"],
            "title": case["title"],
            "config": a.get("config", {}),
        }
        if a.get("guide_path"):
            body["guide_path"] = container_path(a["guide_path"])
        task = owner("sources/tasks", body)
        invite = owner("tasks/" + task["id"] + "/invitations", {"label": a["name"]})
        a["url"] = invite["url"]
        created.append(task["id"])

    def contribute(pair):
        index, a = pair
        service = ["guest_b", "guest_c", "guest_d"][index]
        data = json.loads(
            command(COMPOSE + ["exec", "-T", service, "python", "-m", "scenarios.actor"], data=a, timeout=160)
        )
        if screenshot := data.pop("screenshot", None):
            (folder / f"guest-{index}.png").write_bytes(base64.b64decode(screenshot))
        return data

    with ThreadPoolExecutor(max_workers=3) as pool:
        actor_results = list(pool.map(contribute, enumerate(case["actors"])))
    selections = []
    for task_id, a in zip(created, case["actors"]):
        task = owner("tasks/" + task_id)
        assert len(task["submissions"]) == 1, "Retry created duplicate submissions"
        selections.append(
            {
                "task_id": task_id,
                "submission_id": task["submissions"][0]["id"],
                "options": a.get("options", {}),
            }
        )
    preview = owner("compositions", {"selections": selections})
    if profile == "restart":
        (WORK / "crash.json").write_text(json.dumps({"directory": container_path(folder)}))
        try:
            owner("operations/" + preview["id"] + "/accept", {})
        except Exception:
            pass
        command(COMPOSE + ["restart", "owner"])
        wait_owner()
        operation = owner("operations/" + preview["id"])
    else:
        operation = owner("operations/" + preview["id"] + "/accept", {})
    outputs = verify(case, operation)
    # Repeating an accepted operation must keep identical outputs and modification times.
    mtimes = {p: local_path(p).stat().st_mtime_ns for p in [o["path"] for o in operation["outputs"]]}
    owner("operations/" + preview["id"] + "/accept", {})
    assert mtimes == {p: local_path(p).stat().st_mtime_ns for p in mtimes}
    return {
        "scenario": number,
        "title": case["title"],
        "profile": profile,
        "repetition": repetition,
        "status": "passed",
        "seconds": round(time.monotonic() - started, 3),
        "actors": actor_results,
        "outputs": outputs,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--profiles", nargs="+", default=["normal", "slow", "disconnect", "restart"])
    parser.add_argument("--cases", nargs="+", type=int, default=list(range(1, 11)))
    parser.add_argument("--keep-going", action="store_true")
    args = parser.parse_args()
    wait_owner()
    report = []
    out = WORK / "report.json"
    for profile in args.profiles:
        for repetition in range(1, args.repetitions + 1):
            for number in args.cases:
                try:
                    result = run_case(number, profile, repetition)
                except Exception as exc:
                    result = {
                        "scenario": number,
                        "profile": profile,
                        "repetition": repetition,
                        "status": "failed",
                        "error": re.sub(
                            r"(/c/|/api/v2/guest/)[A-Za-z0-9_-]{40,64}", r"\1<redacted>", str(exc)
                        ),
                    }
                    print(json.dumps(result), flush=True)
                    report.append(result)
                    out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                    if not args.keep_going:
                        return 1
                    continue
                report.append(result)
                out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                print(
                    json.dumps({k: v for k, v in result.items() if k not in ("outputs", "actors")}),
                    flush=True,
                )
    return int(any(r["status"] != "passed" for r in report))


if __name__ == "__main__":
    raise SystemExit(main())
