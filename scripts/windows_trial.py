"""Build and exercise the Windows launcher, then bundle a runnable first invitation."""

import os
import json
from importlib.metadata import distribution, packages_distributions
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile

from PyInstaller.archive.readers import CArchiveReader


def bundled_licenses(executable):
    """Collect distributor-supplied notices for the Python packages in this executable."""
    archive = CArchiveReader(str(executable))
    modules = {name.split(".", 1)[0] for name in archive.open_embedded_archive("PYZ.pyz").toc}
    modules.update(Path(name).parts[0].split(".", 1)[0] for name in archive.toc)
    owners = packages_distributions()
    packages = {name for module in modules for name in owners.get(module, [])}
    packages.discard("coat-collab")
    packages.add("pyinstaller")  # The Windows bootloader is part of the executable.
    licenses = {}
    for name in sorted(packages):
        dist = distribution(name)
        notices = [
            path
            for path in dist.files or ()
            if any(part.endswith(".dist-info") for part in path.parts)
            and (
                "licenses" in path.parts
                or path.name.lower().startswith(("license", "copying", "notice", "copyright", "authors"))
            )
        ]
        if not notices:
            raise RuntimeError(f"Missing third-party license for bundled package {name} {dist.version}")
        for path in notices:
            licenses[f"third-party/{path.as_posix()}"] = Path(path.locate())
    for filename in ("LICENSE.txt", "LICENSE_PYTHON.txt", "LICENSE"):
        source = Path(sys.base_prefix) / filename
        if source.is_file():
            licenses["third-party/Python/LICENSE.txt"] = source
            break
    else:
        raise RuntimeError("Missing license for the bundled Python interpreter.")
    # Some Windows Python distributions ship extra notices beside their native DLLs.
    prefix = Path(sys.base_prefix)
    for path in (prefix / "DLLs").glob("*.txt"):
        licenses[f"third-party/Python/DLLs/{path.name}"] = path
    # Conda keeps upstream notices for native runtime libraries in its package cache.
    binaries = {Path(name).name.lower() for name in archive.toc if name.lower().endswith(".dll")}
    for record in (prefix / "conda-meta").glob("*.json"):
        info = json.loads(record.read_text(encoding="utf-8"))
        if not any(Path(f).name.lower() in binaries for f in info.get("files", ())):
            continue
        cache = info.get("link", {}).get("source")
        if cache:
            directory = Path(cache) / "info" / "licenses"
            for path in directory.rglob("*"):
                if path.is_file():
                    licenses[
                        f"third-party/native/{info['name']}/{path.relative_to(directory).as_posix()}"
                    ] = path
    return licenses


def main():
    root = Path(__file__).resolve().parents[1]
    if sys.platform != "win32":
        raise SystemExit("Build the Windows trial on Windows.")
    environment = os.environ.copy()
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--paths",
        ".",
        "--specpath",
        "build",
        "--name",
        "coat",
        "--collect-all",
        "coat",
        "--collect-all",
        "uvicorn",
    ]
    # A venv based on Windows Conda keeps native dependencies outside its DLLs folder.
    native = Path(sys.base_prefix) / "Library" / "bin"
    sqlite = native / "sqlite3.dll"
    if sqlite.is_file():
        environment["PATH"] = str(native) + os.pathsep + environment.get("PATH", "")
        command.extend(["--add-binary", f"{sqlite};."])
    subprocess.run([*command, "scripts/launcher.py"], cwd=root, env=environment, check=True)
    executable = root / "dist" / "coat.exe"
    archive = root / "dist" / "COAT-Windows-first-use.zip"
    files = {
        "coat.exe": executable,
        "START-HERE.txt": root / "docs" / "first-use.zh-CN.txt",
        "example/first-invitation.srt": root / "examples" / "first-invitation.srt",
        "LICENSE.txt": root / "LICENSE",
        "NOTICE.txt": root / "NOTICE",
        "FONT-LICENSES.txt": root / "FONT-LICENSES.txt",
        **bundled_licenses(executable),
    }
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        for name, source in files.items():
            bundle.write(source, name)
    with TemporaryDirectory() as workspace:
        unpacked = Path(workspace) / "unpacked"
        with ZipFile(archive) as bundle:
            assert set(bundle.namelist()) == set(files)
            for name, source in files.items():
                assert bundle.read(name) == source.read_bytes(), name
            bundle.extractall(unpacked)
        launcher = unpacked / "coat.exe"
        version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        assert subprocess.check_output([launcher, "--version"], text=True).strip() == version
        subprocess.run(
            [sys.executable, "scripts/package_probe.py", Path(workspace) / "probe", "--executable", launcher],
            cwd=root,
            check=True,
        )
    print(archive)


if __name__ == "__main__":
    main()
