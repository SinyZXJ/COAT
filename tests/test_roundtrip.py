"""Exercise the CLI, private binding, submission, review, and real XML adapter."""

import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from xml.dom import minidom

from coat.audio import make_demo_wav
from coat.store import Store

ROOT = Path(__file__).resolve().parent.parent


class BoundRoundTripTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".coat").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="roundtrip-test-", dir=ROOT / ".coat")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.source = self.folder / "Song.sesx"
        shutil.copyfile(ROOT / "tests/fixtures/audition_stereo.sesx", self.source)
        self.original = self.source.read_bytes()
        self.guide = self.folder / "guide.wav"
        self.guide.write_bytes(make_demo_wav())
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "coat",
                "--data-dir",
                str(self.folder / "state"),
                "audition",
                "invite",
                "--session",
                str(self.source),
                "--guide",
                str(self.guide),
                "--start",
                "16",
                "--bpm",
                "120",
                "--bars",
                "4",
                "--title",
                "Test harmony",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.store = Store(self.folder / "state")
        self.addCleanup(self.store.close)
        self.task = self.store.list_tasks()[0]
        self.token = self.task["guest_url"].rsplit("/", 1)[1]

    def contribute(self):
        return self.store.submit(
            self.token,
            {
                "submission_key": str(uuid.uuid4()),
                "contributor": "Test performer",
                "note": "",
                "assets": {
                    "take.wav": {
                        "media_type": "audio/wav",
                        "data_base64": base64.b64encode(self.guide.read_bytes()).decode(),
                    }
                },
                "result": {"take": "take.wav", "timing": {"method": "synthetic-test", "sample_rate": 48000}},
            },
        )["id"]

    def test_cli_to_accepted_session_copy_with_alignment(self):
        guest = self.store.get_guest_task(self.token)
        self.assertNotIn("source_binding", guest)
        self.assertNotIn(str(self.source), json.dumps(guest))
        sid = self.contribute()
        preview = self.store.preview(self.task["id"], sid, {"alignment_offset_ms": 125})
        review = {"decision": "accepted", "preview_id": preview["id"]}
        receipt = self.store.review(self.task["id"], sid, review)
        self.assertEqual(receipt["application"]["status"], "applied", receipt)
        self.assertEqual(self.source.read_bytes(), self.original)
        output = next(
            Path(item["path"]) for item in receipt["application"]["outputs"] if item["path"].endswith(".sesx")
        )
        xml = minidom.parse(str(output))
        clips = xml.getElementsByTagName("audioClip")
        self.assertEqual(len(clips), 2)
        self.assertEqual(int(clips[-1].getAttribute("startPoint")), round(15.875 * 48000))
        self.assertFalse(preview["summary"]["native_audition_open_verified"])
        before = output.read_bytes()
        repeated = self.store.review(self.task["id"], sid, review)
        self.assertEqual(repeated, receipt)
        self.assertEqual(output.read_bytes(), before)

    def test_owner_edit_during_collaboration_preserves_submission_and_source(self):
        sid = self.contribute()
        preview = self.store.preview(self.task["id"], sid, {})
        changed = self.original.replace(b"Guide &amp; percussion", b"Owner's newer edit")
        self.source.write_bytes(changed)
        receipt = self.store.review(
            self.task["id"], sid, {"decision": "accepted", "preview_id": preview["id"]}
        )
        self.assertEqual(receipt["application"]["status"], "conflict")
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertTrue(self.store.get_task(self.task["id"])["submissions"])
        self.assertEqual(list(self.folder.glob("Song.COAT-*.sesx")), [])


if __name__ == "__main__":
    unittest.main()
