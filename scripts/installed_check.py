"""Install the retained wheel into a clean environment, then exercise its server."""

import os
from pathlib import Path
import subprocess
import uuid
import venv


def main():
    root = Path(__file__).resolve().parents[1]
    wheels = list((root / "dist").glob("coat_collab-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError("Build exactly one version in dist before checking the package.")
    folder = root / ".coat" / "installed-check" / uuid.uuid4().hex
    environment = folder / "environment"
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    clean = dict(os.environ)
    clean.pop("PYTHONPATH", None)
    subprocess.run(
        [str(python), "-I", "-m", "pip", "install", str(wheels[0])], check=True, cwd=folder, env=clean
    )
    subprocess.run(
        [str(python), "-I", str(root / "scripts/package_probe.py"), str(folder)],
        check=True,
        cwd=folder,
        env=clean,
    )


if __name__ == "__main__":
    main()
