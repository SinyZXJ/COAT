"""Assemble the checked release downloads for the version in this checkout."""

import argparse
from email.parser import BytesParser
import hashlib
from pathlib import Path
import shutil
import tarfile
import tomllib
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_dist", type=Path)
    parser.add_argument("windows_zip", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    stem = f"coat_collab-{version}"
    wheel = args.python_dist / f"{stem}-py3-none-any.whl"
    source = args.python_dist / f"{stem}.tar.gz"
    dist_info = f"{stem}.dist-info"
    web = root / "coat" / "web"
    with ZipFile(wheel) as whl, tarfile.open(source, "r:gz") as sdist, ZipFile(args.windows_zip) as win:
        metadata = BytesParser().parsebytes(whl.read(f"{dist_info}/METADATA"))
        source_metadata = BytesParser().parsebytes(sdist.extractfile(f"{stem}/PKG-INFO").read())
        for meta in (metadata, source_metadata):
            if meta["Version"] != version or meta["License-Expression"] != project["license"]:
                raise ValueError("Release metadata differs from pyproject.toml")
        for name in project["license-files"]:
            expected = (root / name).read_bytes()
            windows_name = name + ".txt" if name in {"LICENSE", "NOTICE"} else name
            # Artifacts come from independent checkouts on Windows and Linux.
            texts = [
                whl.read(f"{dist_info}/licenses/{name}"),
                sdist.extractfile(f"{stem}/{name}").read(),
                win.read(windows_name),
            ]
            if any(t.splitlines() != expected.splitlines() for t in texts):
                raise ValueError(f"Missing or different license text: {name}")
        for path in web.iterdir():
            if path.is_file():
                member = f"coat/web/{path.name}"
                expected = path.read_bytes()
                if whl.read(member) != expected or sdist.extractfile(f"{stem}/{member}").read() != expected:
                    raise ValueError(f"Different web resource in Python release files: {member}")
        if win.testzip() or not {"coat.exe", "third-party/Python/LICENSE.txt"}.issubset(win.namelist()):
            raise ValueError("Windows archive is incomplete")

    args.output.mkdir(parents=True, exist_ok=True)
    checksums = []
    for original, name in [
        (wheel, wheel.name),
        (source, source.name),
        (args.windows_zip, "COAT-Windows-first-use.zip"),
    ]:
        destination = args.output / name
        if original.resolve() != destination.resolve():
            shutil.copyfile(original, destination)
        with destination.open("rb") as stream:
            checksums.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {name}")
    (args.output / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
