"""Audio and capability regressions retained from the v1 Store tests."""

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import uuid
import wave

from coat.audio import AudioError, inspect_wav
from coat.store import Store, StoreError

ROOT = Path(__file__).resolve().parents[1]


def wav_bytes(duration=1, rate=8000, channels=1):
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"\0\0" * int(duration * rate) * channels)
    return output.getvalue()


def asset(data):
    return {"media_type": "audio/wav", "data_base64": base64.b64encode(data).decode()}


def task_payload(audio=None):
    return {
        "kind": "audio.record",
        "adapter_version": 1,
        "title": "A contribution",
        "instructions": "Sing one phrase",
        "config": {"bpm": 120, "beats_per_bar": 2, "bars": 1, "count_in_bars": 1},
        "assets": {"guide.wav": asset(wav_bytes() if audio is None else audio)},
    }


def submission_payload(audio=None):
    return {
        "submission_key": str(uuid.uuid4()),
        "contributor": "Alice",
        "note": "Take one",
        "result": {
            "take": "take.wav",
            "timing": {"method": "audio-worklet", "sample_rate": 8000, "guide_start_frame": 100},
        },
        "assets": {"take.wav": asset(wav_bytes() if audio is None else audio)},
    }


class StoreTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".coat").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="store-v2-test-", dir=ROOT / ".coat")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.store = Store(self.folder / "state")
        self.addCleanup(self.store.close)

    def task(self, bound=False):
        binding, audio = None, wav_bytes()
        if bound:
            source = self.folder / "song.sesx"
            source.write_bytes((ROOT / "tests/fixtures/audition_stereo.sesx").read_bytes())
            binding = {"session_path": str(source), "start_seconds": 10}
            audio = wav_bytes(rate=48000)
        result = self.store.create_task(task_payload(audio), binding=binding)
        return result, result["guest_url"].rsplit("/", 1)[-1]

    def test_private_binding_not_shared_and_owner_persists(self):
        task, token = self.task(bound=True)
        for hidden in ("source_binding", "submissions", str(self.folder)):
            self.assertNotIn(hidden, json.dumps(self.store.get_guest_task(token)))
        self.assertEqual(task["source_binding"]["session_path"], str(self.folder / "song.sesx"))
        another = Store(self.folder / "state")
        try:
            self.assertEqual(another.owner_token, self.store.owner_token)
            self.assertEqual(another.get_task(task["id"])["id"], task["id"])
        finally:
            another.close()

    def test_revoke_blocks_read_and_submission(self):
        task, token = self.task()
        self.store.revoke_task(task["id"])
        for call in (
            lambda: self.store.get_guest_task(token),
            lambda: self.store.submit(token, submission_payload()),
        ):
            with self.assertRaises(StoreError) as error:
                call()
            self.assertEqual(error.exception.status, 410)
        self.assertEqual(self.store.get_task(task["id"])["id"], task["id"])

    def test_submission_idempotency_canonical_json_and_conflict(self):
        task, token = self.task()
        payload = submission_payload()
        first = self.store.submit(token, payload)
        self.assertEqual(self.store.submit(token, payload), first)
        payload["result"]["timing"] = dict(reversed(list(payload["result"]["timing"].items())))
        self.assertEqual(self.store.submit(token, payload), first)
        payload["note"] = "Changed"
        with self.assertRaises(StoreError) as error:
            self.store.submit(token, payload)
        self.assertEqual(error.exception.code, "idempotency_conflict")
        self.assertEqual(len(self.store.get_task(task["id"])["submissions"]), 1)

    def test_accept_exports_raw_unchanged_and_is_idempotent(self):
        task, token = self.task()
        sid = self.store.submit(token, submission_payload())["id"]
        preview = self.store.preview(task["id"], sid, {"alignment_offset_ms": 23})
        self.assertEqual(preview["summary"]["alignment_offset_ms"], 23)
        self.assertFalse(preview["summary"]["native_audition_open_verified"])
        decision = {"decision": "accepted", "preview_id": preview["id"]}
        accepted = self.store.review(task["id"], sid, decision)
        self.assertEqual(accepted["application"]["status"], "applied")
        output = Path(accepted["application"]["outputs"][0]["path"])
        self.assertEqual(output.read_bytes(), wav_bytes())
        before = output.stat().st_mtime_ns
        self.assertEqual(self.store.review(task["id"], sid, decision), accepted)
        self.assertEqual(output.stat().st_mtime_ns, before)
        with self.assertRaises(StoreError):
            self.store.review(task["id"], sid, {"decision": "rejected"})

    def test_concurrent_duplicate_submit_creates_one_record(self):
        task, token = self.task()
        other = Store(self.folder / "state")
        self.addCleanup(other.close)
        barrier = threading.Barrier(2)
        payload = submission_payload()

        def submit(store):
            barrier.wait(timeout=5)
            return store.submit(token, payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, (self.store, other)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(self.store.get_task(task["id"])["submissions"]), 1)

    def test_bound_rate_and_tight_duration_checked_before_submission(self):
        task, token = self.task(bound=True)
        for data, code in (
            (wav_bytes(rate=16000), "sample_rate_mismatch"),
            (wav_bytes(duration=1.101, rate=48000), "duration_mismatch"),
            (wav_bytes(duration=0.899, rate=48000), "duration_mismatch"),
        ):
            with self.assertRaises(StoreError) as error:
                self.store.submit(token, submission_payload(data))
            self.assertEqual(error.exception.code, code)
        self.assertEqual(self.store.get_task(task["id"])["submissions"], [])
        self.assertEqual(
            self.store.submit(token, submission_payload(wav_bytes(duration=1.05, rate=48000)))["status"],
            "pending",
        )
        with self.assertRaises(StoreError) as error:
            self.store.create_task(
                task_payload(), binding={"session_path": str(self.folder / "song.sesx"), "start_seconds": 1}
            )
        self.assertEqual(error.exception.code, "sample_rate_mismatch")

    def test_guide_duration_matches_musical_grid_and_limit(self):
        changed = task_payload()
        changed["config"]["beats_per_bar"] = 4
        for payload in (
            changed,
            task_payload(wav_bytes(duration=1.101)),
            task_payload(wav_bytes(duration=0.899)),
        ):
            with self.assertRaises(StoreError) as error:
                self.store.create_task(payload)
            self.assertEqual(error.exception.code, "guide_duration_mismatch")
        payload = task_payload()
        payload["config"]["bars"] = 61
        with self.assertRaises(StoreError) as error:
            self.store.create_task(payload)
        self.assertEqual(error.exception.code, "task_duration_limit")
        self.assertEqual(self.store.list_tasks(), [])
        task = self.store.create_task(task_payload(wav_bytes(duration=1.1)))
        self.assertAlmostEqual(task["context"]["duration_seconds"], 1.1)

    def test_validation_rejects_truncated_nonpcm_duration_and_nonfinite(self):
        data = wav_bytes()
        for invalid in (data[:-2], data[:20] + b"\x03\x00" + data[22:], wav_bytes(duration=63)):
            with self.assertRaises(AudioError):
                inspect_wav(invalid)
        payload = task_payload()
        payload["config"]["bpm"] = float("nan")
        with self.assertRaises(StoreError):
            self.store.create_task(payload)
        _, token = self.task()
        payload = submission_payload()
        payload["result"]["timing"]["sample_rate"] = float("inf")
        with self.assertRaises(StoreError):
            self.store.submit(token, payload)
        with self.assertRaises(StoreError):
            self.store.submit(token, submission_payload(wav_bytes(duration=5)))

    def test_lone_surrogate_text_is_rejected_before_persistence(self):
        invalid = chr(0xD800)
        for field in ("title", "instructions"):
            with self.subTest(field=field):
                with self.assertRaises(StoreError) as error:
                    self.store.create_task({**task_payload(), field: invalid})
                self.assertEqual(error.exception.status, 400)
        self.assertEqual(self.store.list_tasks(), [])
        task, token = self.task()
        for field in ("contributor", "note"):
            with self.subTest(field=field):
                with self.assertRaises(StoreError) as error:
                    self.store.submit(token, {**submission_payload(), field: invalid})
                self.assertEqual(error.exception.status, 400)
        self.assertEqual(self.store.get_task(task["id"])["submissions"], [])


if __name__ == "__main__":
    unittest.main()
