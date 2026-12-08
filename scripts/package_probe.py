"""Run only with an installed package, in Python isolated mode."""

from contextlib import closing
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid

import httpx
import coat
from coat.client import Client
from coat.paths import web_directory


def main(folder, executable=None):
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if executable is None:
        assert Path(coat.__file__).is_relative_to(sys.prefix), (
            "Imported the checkout instead of the installed package."
        )
    assert (web_directory() / "app.js").is_file()
    source = folder / "article.md"
    source.write_text("A draft\nPrivate notes\n", encoding="utf-8")
    data = folder / "state"
    log = (folder / "server.log").open("w", encoding="utf-8")
    launcher = [str(executable.resolve())] if executable else [sys.executable, "-I", "-m", "coat"]
    process = subprocess.Popen(
        launcher
        + ([] if executable else ["start"])
        + [
            str(folder),
            "--data-dir",
            str(data),
            "--port",
            "0",
            "--guest-port",
            "0",
            "--lan",
            "--no-browser",
        ],
        stdout=log,
        stderr=log,
    )
    try:
        runtime = data / "runtime.json"
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Installed server exited; inspect its local log.")
            if runtime.exists():
                state = json.loads(runtime.read_text())
                try:
                    if httpx.get(state["owner_url"] + "/api/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
            time.sleep(0.1)
        else:
            raise RuntimeError("Installed server did not become ready.")
        with closing(sqlite3.connect(data / "kernel.sqlite3")) as db:
            token = db.execute("SELECT value FROM settings WHERE key='owner_token'").fetchone()[0]
        with httpx.Client(base_url=state["owner_url"], headers={"Authorization": "Bearer " + token}) as owner:
            web = web_directory()
            page = owner.get("/")
            page.raise_for_status()
            assert page.content == (web / "index.html").read_bytes()
            assert page.text.index('href="/styles.css"') < page.text.index('href="/raincoat.css"')
            for asset in (
                "app.js",
                "styles.css",
                "raincoat.css",
                "storage.js",
                "audio-workspace.js",
                "editors.js",
                "coat-mascot.png",
                "patrick-hand.woff2",
                "nunito.woff2",
                "jetbrains-mono.woff2",
            ):
                response = owner.get("/" + asset)
                response.raise_for_status()
                assert response.content == (web / asset).read_bytes(), asset

            def call(route, payload):
                response = owner.post("/api/v2/owner/" + route, json=payload)
                response.raise_for_status()
                return response.json()

            task = call(
                "sources/tasks",
                {"path": str(source), "scope": {"start": 0, "end": 7}, "title": "Installed collaboration"},
            )
            url = f"http://127.0.0.1:{state['guest_port']}/c/" + task["guest_url"].rsplit("/", 1)[-1]
            with Client(url) as guest:
                receipt = guest.submit({"replacement": "A contribution"}, "Blair", key=str(uuid.uuid4()))
            plan = call(
                "compositions", {"selections": [{"task_id": task["id"], "submission_id": receipt["id"]}]}
            )
            result = call("operations/" + plan["id"] + "/accept", {})
            assert result["status"] == "applied"
            assert Path(result["outputs"][0]["path"]).read_text() == "A contribution\nPrivate notes\n"
            assert source.read_text() == "A draft\nPrivate notes\n"
            public = httpx.get(
                f"http://127.0.0.1:{state['guest_port']}/api/v2/owner/tasks",
                headers={"Authorization": "Bearer " + token},
            )
            assert public.status_code == 404
        print(
            json.dumps(
                {"version": coat.__version__, "installed_workflow": "passed", "public_owner_routes": "absent"}
            )
        )
    finally:
        if executable and sys.platform == "win32" and process.poll() is None:
            # A one-file launcher hosts the server in a child of its bootloader.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False
            )
        else:
            process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--executable", type=Path)
    args = parser.parse_args()
    main(args.folder, args.executable)
