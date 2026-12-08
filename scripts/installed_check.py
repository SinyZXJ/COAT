"""Install the retained wheel into a clean environment, then exercise its server."""

import os
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import uuid
import venv
from zipfile import ZipFile


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    wheels = [args.wheel.resolve()] if args.wheel else list((root / "dist").glob("coat_collab-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError("Build exactly one version in dist before checking the package.")
    folder = root / ".coat" / "installed-check" / uuid.uuid4().hex
    environment = folder / "environment"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    clean = dict(os.environ)
    clean.pop("PYTHONPATH", None)

    def call(command, **kwargs):
        return subprocess.run(command, cwd=folder, env=clean, check=True, **kwargs)

    previous = folder / "previous"
    previous.mkdir()
    archive = subprocess.check_output(["git", "archive", "--format=zip", "v0.3.0a2"], cwd=root)
    with ZipFile(io.BytesIO(archive)) as package:
        package.extractall(previous)
    call(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-build-isolation",
            "--no-deps",
            "-w",
            str(folder),
            str(previous),
        ]
    )
    (published,) = folder.glob("coat_collab-0.3.0a2-*.whl")
    call([str(python), "-I", "-m", "pip", "install", str(published)])
    upgrade = [str(python), "-I", str(root / "scripts/upgrade_probe.py")]
    call([*upgrade, "before", str(folder)])
    subprocess.run(
        [str(python), "-I", "-m", "pip", "install", str(wheels[0])], check=True, cwd=folder, env=clean
    )
    fresh = folder / "clean-install"
    venv.EnvBuilder(with_pip=True).create(fresh)
    fresh_python = fresh / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    call([str(fresh_python), "-I", "-m", "pip", "install", str(wheels[0])])
    call([str(fresh_python), "-I", str(root / "scripts/package_probe.py"), str(fresh)])
    interrupted = subprocess.run([*upgrade, "interrupt", str(folder)], cwd=folder, env=clean)
    if interrupted.returncode != 23:
        raise RuntimeError("Upgrade probe failed before the controlled interruption.")
    verified = call([*upgrade, "recover", str(folder)], capture_output=True, text=True)
    result = json.loads(verified.stdout)
    result["wheel_sha256"] = hashlib.sha256(wheels[0].read_bytes()).hexdigest()
    result["platform"] = sys.platform
    print(json.dumps(result))
    (folder / "upgrade-results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(folder)


if __name__ == "__main__":
    main()
