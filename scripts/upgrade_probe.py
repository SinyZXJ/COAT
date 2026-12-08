"""Run with -I in the installed environment, before and after upgrading the same data directory."""

import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from coat import __version__
from coat.kernel import Kernel, KernelError
from coat.store import Store


def run(phase, folder):
    state = folder / "state"
    manifest = folder / "probe-private.json"
    source = folder / "brief.txt"
    original = b"Draft\r\nPrivate appendix\r\n"
    store = Store(state)
    try:
        if phase == "before":
            source.write_bytes(original)
            task = store.create_task(
                {"kind": "text.replace", "title": "Revise the heading", "config": {}},
                binding={"path": str(source), "start": 0, "end": 5},
            )
            token = task["guest_url"].rsplit("/", 1)[1]
            body = {
                "contributor": "Editor",
                "submission_key": str(uuid4()),
                "result": {"replacement": "First"},
            }
            accepted = store.submit(token, body)
            op = store.preview(task["id"], accepted["id"], {})
            store.review(task["id"], accepted["id"], {"decision": "accepted", "preview_id": op["id"]})
            path = Path(op["outputs"][0]["path"])
            assert path.read_bytes() == original.replace(b"Draft", b"First")
            manifest.write_text(
                json.dumps(
                    {
                        "version": __version__,
                        "token": token,
                        "task": task["id"],
                        "accepted": op["id"],
                        "output": str(path),
                    }
                )
            )
            return
        saved = json.loads(manifest.read_text())
        assert saved["version"] != __version__
        assert store.get_guest_task(saved["token"])["title"] == "Revise the heading"
        assert store.get_operation(saved["accepted"])["status"] == "applied"
        assert Path(saved["output"]).read_bytes() == original.replace(b"Draft", b"First")
        if phase == "interrupt":
            assert source.read_bytes() == original
            key = str(uuid4())
            body = {"contributor": "Editor", "submission_key": key, "result": {"replacement": "Second"}}
            receipt = store.submit(saved["token"], body)
            assert store.submit(saved["token"], body)["id"] == receipt["id"]
            op = store.preview(saved["task"], receipt["id"], {})
            saved.update(operation=op["id"], new_path=op["outputs"][0]["path"])
            manifest.write_text(json.dumps(saved))
            finish = Kernel._finish_operation

            def interrupt(instance, operation_id, status, **kwargs):
                if status == "applied":
                    os._exit(23)
                return finish(instance, operation_id, status, **kwargs)

            Kernel._finish_operation = interrupt
            store.review(saved["task"], receipt["id"], {"decision": "accepted", "preview_id": op["id"]})
            raise AssertionError("Publication interruption was not reached.")
        assert phase == "recover"
        assert store.get_operation(saved["operation"])["status"] == "applying"
        output = Path(saved["new_path"])
        stamp = output.stat().st_mtime_ns
        assert store.recover(saved["operation"])["status"] == "applied"
        assert (
            output.read_bytes() == original.replace(b"Draft", b"Second")
            and output.stat().st_mtime_ns == stamp
        )
        assert len(store.get_task(saved["task"])["submissions"]) == 2
        assert source.read_bytes() == original
        late = store.submit(
            saved["token"],
            {"contributor": "Editor", "submission_key": str(uuid4()), "result": {"replacement": "Third"}},
        )
        source.write_bytes(b"Owner's newer text")
        try:
            store.preview(saved["task"], late["id"], {})
        except KernelError as exc:
            assert exc.code == "source_conflict"
        else:
            raise AssertionError("Expected a conflict.")
        assert source.read_bytes() == b"Owner's newer text"
        print(
            json.dumps(
                {
                    "from": saved["version"],
                    "to": __version__,
                    "open_invitation": True,
                    "accepted_output": True,
                    "retry_deduplicated": True,
                    "recovered_publication": True,
                    "changed_source_conflict": True,
                    "original_sha256": hashlib.sha256(original).hexdigest(),
                }
            )
        )
    finally:
        store.close()


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]).resolve())
