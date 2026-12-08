"""Compare native mpv-rendered frames for returned SRT and WebVTT against known captions."""

import argparse
from pathlib import Path
import json
import subprocess
from PIL import Image, ImageChops


def verify(executable, folder):
    returned = json.loads((folder / "returns.json").read_text())
    video = folder / "backdrop.y4m"
    width, height = 640, 360
    frame = b"FRAME\n" + bytes([48]) * (width * height) + bytes([128]) * (width * height // 2)
    video.write_bytes(b"YUV4MPEG2 W640 H360 F2:1 Ip A1:1 C420\n" + frame * 12)
    expected = folder / "expected.srt"
    expected.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nDoors at ten\n\n2\n00:00:03,000 --> 00:00:05,000\nNext speaker\n",
        encoding="utf-8",
    )

    def render(label, subtitles):
        directory = folder / label
        directory.mkdir(exist_ok=True)
        args = [
            str(executable),
            "--no-config",
            "--audio=no",
            "--sub-auto=no",
            "--osd-level=0",
            "--vo=image",
            "--vo-image-format=png",
            "--vo-image-outdir=" + str(directory),
            "--untimed",
            "--frames=12",
            "--quiet",
        ]
        if subtitles:
            args += ["--sub-file=" + str(subtitles), "--sid=1", "--vf=sub"]
        subprocess.run([*args, str(video)], check=True, timeout=60, capture_output=True)
        pictures = sorted(directory.glob("*.png"))
        assert len(pictures) == 12
        return [Image.open(pictures[i]).convert("RGB") for i in (2, 5, 7)]

    def same(a, b):
        return ImageChops.difference(a, b).getbbox() is None

    reference = render("expected-frames", expected)
    plain = render("plain-frames", None)
    old = render("original-frames", folder / "captions.srt")
    assert not same(reference[0], plain[0]) and not same(reference[0], old[0])
    assert same(reference[1], plain[1]) and same(reference[2], old[2]) and not same(reference[2], plain[2])
    for fmt in ("srt", "vtt"):
        frames = render(fmt + "-frames", folder / returned[fmt])
        assert all(same(frame, wanted) for frame, wanted in zip(frames, reference))
    version = subprocess.check_output([str(executable), "--version"], text=True).splitlines()[0]
    record = {
        "player": version,
        "checks": {"1.0 s": "Doors at ten", "2.5 s": "no subtitle", "3.5 s": "Next speaker"},
        "verified": ["SRT", "WebVTT"],
        "comparison": "native mpv frames at all three times matched the expected render",
    }
    (folder / "player.json").write_text(json.dumps(record, indent=2))
    print(json.dumps(record))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    verify(args.executable.resolve(), args.folder.resolve())
