"""Build and exercise the Windows launcher, then bundle a runnable first invitation."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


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
    subprocess.run([executable, "--version"], check=True)
    with TemporaryDirectory() as workspace:
        subprocess.run(
            [sys.executable, "scripts/package_probe.py", workspace, "--executable", executable],
            cwd=root,
            check=True,
        )
    archive = root / "dist" / "COAT-Windows-first-use.zip"
    files = {
        "coat.exe": executable,
        "START-HERE.txt": root / "docs" / "first-use.zh-CN.txt",
        "example/first-invitation.srt": root / "examples" / "first-invitation.srt",
        "LICENSE.txt": root / "LICENSE",
    }
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        for name, source in files.items():
            bundle.write(source, name)
    with ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == set(files)
        for name, source in files.items():
            assert bundle.read(name) == source.read_bytes(), name
    print(archive)


if __name__ == "__main__":
    main()
