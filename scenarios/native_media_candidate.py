"""Create reviewed stereo and subtitle returns from disposable, non-personal test media."""

from array import array
import argparse
import base64
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
from tempfile import mkdtemp
from uuid import uuid4
import wave
from xml.etree import ElementTree as ET

from coat.sources import Sources
from coat.store import Store


def deliver(sources, path, scope, result, assets=None, **settings):
    store = sources.store
    task = sources.create({"path": str(path), "scope": scope, **settings})
    token = task["guest_url"].rsplit("/", 1)[1]
    receipt = store.submit(
        token,
        {"submission_key": str(uuid4()), "contributor": "Fixture", "result": result, "assets": assets or {}},
    )
    preview = store.collaboration.preview([{"task_id": task["id"], "submission_id": receipt["id"]}])
    accepted = store.collaboration.accept(preview["id"])
    assert accepted["status"] == "applied"
    return [Path(p["path"]) for p in accepted["outputs"]]


def run(base, template, guide):
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(dir=base, prefix="native-")).resolve()
    store = Store(folder / "state")
    sources = Sources(store, folder)
    try:
        source = folder / "Stereo check.sesx"
        tree = ET.parse(template)
        (media,) = tree.findall(".//files/file")
        timeline = template.parent / media.get("relativePath")
        local = folder / "timeline.wav"
        shutil.copyfile(timeline, local)
        media.set("relativePath", local.name)
        media.set("absolutePath", str(local))
        tree.write(source, encoding="utf-8", xml_declaration=True)
        reference = folder / "guide.wav"
        shutil.copyfile(guide, reference)
        pcm = array("h")
        for index in range(48000):
            pcm.extend(round(3200 * math.sin(2 * math.pi * f * index / 48000)) for f in (523, 991))
        take = folder / "diagnostic.wav"
        with wave.open(str(take), "wb") as wav:
            wav.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(pcm.tobytes() * 8)
        initial = sha256(source.read_bytes()).hexdigest()
        outputs = deliver(
            sources,
            source,
            {"start_seconds": 2},
            {"take": "take.wav"},
            {
                "take.wav": {
                    "media_type": "audio/wav",
                    "data_base64": base64.b64encode(take.read_bytes()).decode(),
                }
            },
            guide_path=str(reference),
            config={"bpm": 120, "bars": 4, "beats_per_bar": 4},
        )
        (sesx,) = [p for p in outputs if p.suffix == ".sesx"]
        assert sha256(source.read_bytes()).hexdigest() == initial
        returned = {"sesx": sesx.name, "source_sha256": initial}
        for ext in ("srt", "vtt"):
            path = folder / ("captions." + ext)
            times = "1\n00:00:00,000 --> 00:00:02,000\nDoors at nine\n\n2\n00:00:03,000 --> 00:00:05,000\nNext speaker\n"
            contents = (("WEBVTT\n\n" + times.replace(",", ".")) if ext == "vtt" else times).encode()
            path.write_bytes(contents)
            (output,) = deliver(sources, path, {"cue_ids": ["1"]}, {"values": {"1": "Doors at ten"}})
            assert output.read_bytes() == contents.replace(b"nine", b"ten") and path.read_bytes() == contents
            returned[ext] = output.name
        (folder / "returns.json").write_text(json.dumps(returned, indent=2))
    finally:
        store.close()
    print(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("template", type=Path, help="Audition-saved 48 kHz SESX with a single linked guide")
    parser.add_argument("guide", type=Path, help="Eight-second 48 kHz guide WAV")
    args = parser.parse_args()
    run(args.folder, args.template, args.guide)
