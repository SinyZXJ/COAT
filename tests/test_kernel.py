"""Cross-domain kernel contracts: real content, scoped disclosure and recovery."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid

from coat.store import Store, StoreError
from coat.contracts import PreparedTask, PreparedChange, Write
from coat.registry import Registry


ROOT = Path(__file__).resolve().parents[1]


class TwoFileAdapter:
    """An independent fourth adapter; no audio/text/fields implementation reuse."""

    kind, version = "test.two-files", 1

    def __init__(self):
        self.validating = None
        self.continue_validation = None
        self.schema = {
            "type": "object",
            "required": ["value"],
            "additionalProperties": False,
            "properties": {"value": {"type": "string"}},
        }

    def prepare(self, config, assets, binding=None):
        return PreparedTask({}, self.schema, "generic-test", {}, None)

    def validate_result(self, context, result, assets):
        if self.validating:
            self.validating.set()
            if not self.continue_validation.wait(timeout=5):
                raise RuntimeError("Timed out waiting for controlled test interleaving")

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        return PreparedChange(
            {"value": result["value"]},
            [],
            [
                Write(export_dir / "first.dat", ("first:" + result["value"]).encode()),
                Write(export_dir / "second.dat", ("second:" + result["value"]).encode()),
            ],
        )


class KernelContractsTests(unittest.TestCase):
    def setUp(self):
        runtime = ROOT / ".coat"
        runtime.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="kernel-test-", dir=runtime)
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.store = Store(self.folder / "state")
        self.addCleanup(self.store.close)

    def text_task(self, *, selected="A😀 café 文", maximum=200):
        self.source = self.folder / (str(uuid.uuid4()) + ".md")
        self.prefix, self.suffix = "\ufeffPRIVATE-PREFIX-2d771e\r\n", "\r\nPRIVATE-SUFFIX-f43e2a"
        self.original = (self.prefix + selected + self.suffix).encode("utf-8")
        self.source.write_bytes(self.original)
        task = self.store.create_task(
            {
                "kind": "text.replace",
                "adapter_version": 1,
                "title": "Improve a paragraph",
                "instructions": "Make it clearer",
                "config": {"max_length": maximum},
                "assets": {},
            },
            binding={
                "path": str(self.source),
                "start": len(self.prefix),
                "end": len(self.prefix) + len(selected),
            },
        )
        return task, task["guest_url"].rsplit("/", 1)[-1]

    def fields_task(self):
        self.source = self.folder / (str(uuid.uuid4()) + ".json")
        self.document = {
            "private": "PRIVATE-JSON-a934f1",
            "nodes": {
                "door": {"label": "Door", "traversable": False, "hidden": 3842},
                "room": {"label": "Private room"},
            },
            "a/b": {"~field": 5},
        }
        self.original = json.dumps(self.document, ensure_ascii=False, indent=2).encode()
        self.source.write_bytes(self.original)
        self.fields = ["/nodes/door/label", "/nodes/door/traversable", "/a~1b/~0field"]
        task = self.store.create_task(
            {
                "kind": "json.fields",
                "adapter_version": 1,
                "title": "Label a doorway",
                "instructions": "Check these three values",
                "config": {
                    "constraints": {
                        self.fields[0]: {"type": "string", "maxLength": 80},
                        self.fields[1]: {"type": "boolean"},
                        self.fields[2]: {"type": "integer"},
                    }
                },
                "assets": {},
            },
            binding={"path": str(self.source), "pointers": self.fields},
        )
        return task, task["guest_url"].rsplit("/", 1)[-1]

    def submit(self, token, result, **extra):
        payload = {
            "submission_key": str(uuid.uuid4()),
            "contributor": "A collaborator",
            "note": "Reviewed locally",
            "result": result,
            "assets": {},
        }
        payload.update(extra)
        return self.store.submit(token, payload)

    def accept(self, task, submission, preview=None):
        preview = preview or self.store.preview(task["id"], submission["id"], {})
        return self.store.review(
            task["id"], submission["id"], {"decision": "accepted", "preview_id": preview["id"]}
        )

    def assert_receipt(self, reviewed, expected):
        application = reviewed["application"]
        self.assertEqual(application["status"], "applied", reviewed)
        outputs = application["outputs"]
        self.assertEqual(len(outputs), 1)
        target = Path(outputs[0]["path"])
        self.assertNotEqual(target, self.source)
        self.assertEqual(target.read_bytes(), expected)
        self.assertEqual(outputs[0]["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual(self.source.read_bytes(), self.original)
        return target

    def test_text_unicode_scope_preview_and_actual_copy(self):
        task, token = self.text_task()
        shared = self.store.get_guest_task(token)
        self.assertEqual(shared["context"]["text"], "A😀 café 文")
        self.assertEqual(shared["context"]["offset_unit"], "unicode_codepoints")
        for hidden in ("PRIVATE-PREFIX", "PRIVATE-SUFFIX", str(self.source), "source_binding", "submissions"):
            self.assertNotIn(hidden, json.dumps(shared))
        submitted = self.submit(token, {"replacement": "新的👋 paragraph"})
        preview = self.store.preview(task["id"], submitted["id"], {})
        self.assertEqual(preview["status"], "prepared")
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertTrue(preview["outputs"])
        for output in preview["outputs"]:
            self.assertFalse(Path(output["path"]).exists(), "Preview published a destination")
        reviewed = self.accept(task, submitted, preview)
        expected = (self.prefix + "新的👋 paragraph" + self.suffix).encode("utf-8")
        target = self.assert_receipt(reviewed, expected)
        before = target.stat().st_mtime_ns
        repeated = self.accept(task, submitted, preview)
        self.assertEqual(repeated, reviewed)
        self.assertEqual(target.stat().st_mtime_ns, before)

    def test_structured_scope_pointer_escaping_and_unrelated_values_preserved(self):
        task, token = self.fields_task()
        shared = self.store.get_guest_task(token)
        exposed = shared["context"]["fields"]
        self.assertEqual({f["path"] for f in exposed}, set(self.fields))
        for hidden in ("PRIVATE-JSON", "Private room", "3842", str(self.source)):
            self.assertNotIn(hidden, json.dumps(shared))
        submission = self.submit(
            token, {"values": {self.fields[0]: "Exit 出口", self.fields[1]: True, self.fields[2]: 8}}
        )
        reviewed = self.accept(task, submission)
        self.assertEqual(reviewed["application"]["status"], "applied", reviewed)
        output = Path(reviewed["application"]["outputs"][0]["path"])
        expected = json.loads(self.original)
        expected["nodes"]["door"].update(label="Exit 出口", traversable=True)
        expected["a/b"]["~field"] = 8
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), expected)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_unknown_adapter_and_version_are_not_silently_reinterpreted(self):
        for kind, version in (("arbitrary.module:run", 1), ("text.replace", 999)):
            with self.subTest(kind=kind, version=version), self.assertRaises(StoreError):
                self.store.create_task(
                    {
                        "kind": kind,
                        "adapter_version": version,
                        "title": "Unknown",
                        "instructions": "",
                        "config": {"text": "hello"},
                        "assets": {},
                    }
                )
        self.assertEqual(self.store.list_tasks(), [])

    def test_result_scope_and_schema_rejection_have_no_submission_side_effects(self):
        task, token = self.fields_task()
        valid = {self.fields[0]: "Exit", self.fields[1]: True, self.fields[2]: 8}
        attempts = [
            {"values": {**valid, "/private": "changed"}},
            {"values": {**valid, self.fields[1]: "true"}},
            {"values": {self.fields[0]: "Missing required values"}},
            {"values": valid, "output_path": "/unexpected"},
        ]
        for result in attempts:
            with self.subTest(result=result), self.assertRaises(StoreError):
                self.submit(token, result)
        self.assertEqual(self.store.get_task(task["id"])["submissions"], [])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_changed_source_after_preview_is_a_conflict_and_preserves_contribution(self):
        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "A useful edit"})
        preview = self.store.preview(task["id"], submission["id"], {})
        changed = self.original + b"\r\nOwner's newer changes"
        self.source.write_bytes(changed)
        reviewed = self.accept(task, submission, preview)
        self.assertEqual(reviewed["application"]["status"], "conflict", reviewed)
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertTrue(self.store.get_task(task["id"])["submissions"])
        for output in preview["outputs"]:
            self.assertFalse(Path(output["path"]).exists())

    def test_unknown_and_cross_task_preview_cannot_authorize_writes(self):
        first, first_token = self.text_task(selected="One")
        a = self.submit(first_token, {"replacement": "First replacement"})
        preview = self.store.preview(first["id"], a["id"], {})
        second, second_token = self.text_task(selected="Two")
        b = self.submit(second_token, {"replacement": "Second replacement"})
        for preview_id in (str(uuid.uuid4()), preview["id"]):
            with self.subTest(preview_id=preview_id), self.assertRaises(StoreError):
                self.store.review(second["id"], b["id"], {"decision": "accepted", "preview_id": preview_id})
        for output in preview["outputs"]:
            self.assertFalse(Path(output["path"]).exists())

    def test_concurrent_accept_across_connections_publishes_once(self):
        from coat.kernel import publisher

        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "Once only"})
        preview = self.store.preview(task["id"], submission["id"], {})
        other = Store(self.folder / "state")
        self.addCleanup(other.close)
        start = threading.Barrier(2)
        published = []
        original_publish = publisher.publish_new

        def publish(*args, **kwargs):
            published.append(str(args[0] if args else kwargs["path"]))
            return original_publish(*args, **kwargs)

        def accept(store):
            start.wait(timeout=5)
            return store.review(
                task["id"], submission["id"], {"decision": "accepted", "preview_id": preview["id"]}
            )

        with patch.object(publisher, "publish_new", side_effect=publish):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(accept, (self.store, other)))
        self.assertEqual(len(published), len(preview["outputs"]))
        self.assertEqual(self.store.get_operation(preview["id"])["status"], "applied", results)

    def test_publish_then_database_interruption_recovers_without_republishing(self):
        from coat.kernel import Kernel, publisher

        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "Survives a restart"})
        preview = self.store.preview(task["id"], submission["id"], {})
        finish = Kernel._finish_operation

        def interrupt(instance, operation_id, status, **kwargs):
            if status == "applied":
                raise KeyboardInterrupt("simulated termination after output publication")
            return finish(instance, operation_id, status, **kwargs)

        with patch.object(Kernel, "_finish_operation", new=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.accept(task, submission, preview)
        expected = (self.prefix + "Survives a restart" + self.suffix).encode()
        for output in preview["outputs"]:
            self.assertEqual(Path(output["path"]).read_bytes(), expected)
        restarted = Store(self.folder / "state")
        self.addCleanup(restarted.close)
        with patch.object(publisher, "publish_new") as publish:
            recovered = restarted.recover(preview["id"])
            publish.assert_not_called()
        self.assertEqual(recovered["status"], "applied", recovered)
        self.assertEqual(restarted.get_operation(preview["id"])["status"], "applied")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_staged_content_tampering_never_publishes_an_unreviewed_change(self):
        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "The reviewed wording"})
        preview = self.store.preview(task["id"], submission["id"], {})
        staged = self.folder / "state" / "operations" / preview["id"] / "staged" / "0.blob"
        self.assertTrue(staged.is_file(), "Test must corrupt the real staging file")
        staged.write_bytes(b"A different unreviewed payload")
        reviewed = self.accept(task, submission, preview)
        self.assertEqual(reviewed["status"], "accepted")
        self.assertEqual(reviewed["application"]["status"], "conflict", reviewed)
        self.assertEqual(reviewed["application"]["error_code"], "staging_integrity")
        for item in preview["outputs"]:
            self.assertFalse(Path(item["path"]).exists())
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_a_different_file_at_recovery_destination_is_never_adopted(self):
        from coat.kernel import publisher

        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "The expected wording"})
        preview = self.store.preview(task["id"], submission["id"], {})
        # Stop before publication after the applying journal was persisted.
        with patch.object(publisher, "publish_new", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.accept(task, submission, preview)
        output = Path(preview["outputs"][0]["path"])
        output.write_bytes(b"Created by another application")
        restarted = Store(self.folder / "state")
        self.addCleanup(restarted.close)
        with patch.object(publisher, "publish_new") as publish:
            recovered = restarted.recover(preview["id"])
            publish.assert_not_called()
        self.assertNotEqual(recovered["status"], "applied", recovered)
        self.assertEqual(output.read_bytes(), b"Created by another application")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_v1_database_is_retained_without_implicit_migration(self):
        legacy_dir = self.folder / "legacy"
        legacy_dir.mkdir()
        legacy = legacy_dir / "coat.sqlite3"
        original = b"v1 database sentinel; do not open or rewrite"
        legacy.write_bytes(original)
        fresh = Store(legacy_dir)
        self.addCleanup(fresh.close)
        self.assertEqual(legacy.read_bytes(), original)
        self.assertTrue((legacy_dir / "kernel.sqlite3").is_file())
        self.assertEqual(fresh.list_tasks(), [])

    def custom_task(self):
        adapter = TwoFileAdapter()
        registry = Registry([adapter])
        store = Store(self.folder / "custom", registry=registry)
        self.addCleanup(store.close)
        task = store.create_task(
            {"kind": adapter.kind, "adapter_version": 1, "title": "Two outputs", "config": {}, "assets": {}}
        )
        return adapter, registry, store, task, task["guest_url"].rsplit("/", 1)[-1]

    @staticmethod
    def generic_payload(value="new"):
        return {
            "submission_key": str(uuid.uuid4()),
            "contributor": "A person or agent",
            "note": "",
            "result": {"value": value},
            "assets": {},
        }

    def test_fourth_adapter_and_partial_publish_recovery_complete_only_missing_file(self):
        from coat.kernel import publisher

        _, registry, store, task, token = self.custom_task()
        submission = store.submit(token, self.generic_payload())
        preview = store.preview(task["id"], submission["id"], {})
        publish = publisher.publish_new
        calls = []

        def stop_second(path, data):
            calls.append(path)
            if len(calls) == 2:
                raise KeyboardInterrupt("simulated crash between output files")
            return publish(path, data)

        with patch.object(publisher, "publish_new", side_effect=stop_second):
            with self.assertRaises(KeyboardInterrupt):
                store.review(
                    task["id"], submission["id"], {"decision": "accepted", "preview_id": preview["id"]}
                )
        outputs = [Path(item["path"]) for item in preview["outputs"]]
        self.assertEqual(outputs[0].read_bytes(), b"first:new")
        self.assertFalse(outputs[1].exists())
        first_mtime = outputs[0].stat().st_mtime_ns
        restarted = Store(self.folder / "custom", registry=registry)
        self.addCleanup(restarted.close)
        with patch.object(publisher, "publish_new", wraps=publish) as resumed:
            recovered = restarted.recover(preview["id"])
        self.assertEqual(recovered["status"], "applied", recovered)
        self.assertEqual(resumed.call_count, 1)
        self.assertEqual(Path(resumed.call_args.args[0]), outputs[1])
        self.assertEqual(outputs[0].stat().st_mtime_ns, first_mtime)
        self.assertEqual(outputs[1].read_bytes(), b"second:new")

    def test_revocation_during_adapter_validation_is_rechecked_transactionally(self):
        adapter, registry, store, task, token = self.custom_task()
        other = Store(self.folder / "custom", registry=registry)
        self.addCleanup(other.close)
        adapter.validating, adapter.continue_validation = threading.Event(), threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(store.submit, token, self.generic_payload())
            try:
                self.assertTrue(adapter.validating.wait(timeout=5))
                other.revoke_task(task["id"])
            finally:
                adapter.continue_validation.set()
            with self.assertRaises(StoreError) as error:
                future.result(timeout=5)
        self.assertEqual(error.exception.code, "capability_closed")
        self.assertEqual(store.get_task(task["id"])["submissions"], [])

    def test_submission_quota_is_shared_between_independent_connections(self):
        import coat.kernel as kernel

        _, registry, store, task, token = self.custom_task()
        other = Store(self.folder / "custom", registry=registry)
        self.addCleanup(other.close)
        start = threading.Barrier(2)

        def submit(connection):
            start.wait(timeout=5)
            try:
                return connection.submit(token, self.generic_payload())
            except StoreError as exc:
                return {"error": exc.code, "status": exc.status}

        with patch.object(kernel, "MAX_SUBMISSIONS", 1):
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(submit, (store, other)))
        self.assertEqual(sum("id" in outcome for outcome in outcomes), 1, outcomes)
        self.assertIn({"error": "submission_limit", "status": 429}, outcomes)
        self.assertEqual(len(store.get_task(task["id"])["submissions"]), 1)

    def test_expired_capability_blocks_reads_assets_and_writes(self):
        import coat.kernel as kernel
        from datetime import datetime, timedelta, timezone

        task, token = self.text_task()
        future = datetime.now(timezone.utc) + timedelta(days=8)
        with patch.object(kernel, "_now", return_value=future):
            for call in (
                lambda: self.store.get_guest_task(token),
                lambda: self.store.task_asset("anything", token=token),
                lambda: self.submit(token, {"replacement": "Too late"}),
            ):
                with self.assertRaises(StoreError) as error:
                    call()
                self.assertEqual(error.exception.code, "capability_expired")
            self.assertEqual(self.store.get_task(task["id"])["status"], "expired")

    def test_adapter_with_unknown_schema_keyword_is_rejected_at_creation(self):
        adapter = TwoFileAdapter()
        adapter.schema = {"type": "object", "oneOf": [{"type": "object"}]}
        store = Store(self.folder / "bad-schema", registry=Registry([adapter]))
        self.addCleanup(store.close)
        with self.assertRaises(StoreError) as error:
            store.create_task({"kind": adapter.kind, "title": "Invalid schema", "config": {}, "assets": {}})
        self.assertEqual(error.exception.code, "invalid_schema")
        self.assertEqual(store.list_tasks(), [])

    def test_abrupt_process_exit_after_publication_is_recoverable(self):
        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "A durable edit"})
        preview = self.store.preview(task["id"], submission["id"], {})
        script = """
import os, sys
from coat.kernel import Kernel
from coat.store import Store
finish = Kernel._finish_operation
def terminate(instance, operation_id, status, **kwargs):
    if status == 'applied':
        os._exit(23)
    return finish(instance, operation_id, status, **kwargs)
Kernel._finish_operation = terminate
store = Store(sys.argv[1])
store.review(sys.argv[2], sys.argv[3], {'decision': 'accepted', 'preview_id': sys.argv[4]})
"""
        exited = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(self.folder / "state"),
                task["id"],
                submission["id"],
                preview["id"],
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(exited.returncode, 23, exited.stderr)
        restarted = Store(self.folder / "state")
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.get_operation(preview["id"])["status"], "applying")
        output = Path(preview["outputs"][0]["path"])
        before = output.stat().st_mtime_ns
        recovered = restarted.recover(preview["id"])
        self.assertEqual(recovered["status"], "applied", recovered)
        self.assertEqual(output.read_bytes(), (self.prefix + "A durable edit" + self.suffix).encode())
        self.assertEqual(output.stat().st_mtime_ns, before)

    def test_recovery_does_not_adopt_completed_output_after_source_changes(self):
        from coat.kernel import Kernel, publisher

        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "Based on the earlier version"})
        preview = self.store.preview(task["id"], submission["id"], {})
        finish = Kernel._finish_operation

        def interrupt(instance, operation_id, status, **kwargs):
            if status == "applied":
                raise KeyboardInterrupt()
            return finish(instance, operation_id, status, **kwargs)

        with patch.object(Kernel, "_finish_operation", new=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.accept(task, submission, preview)
        output = Path(preview["outputs"][0]["path"])
        completed_bytes = output.read_bytes()
        self.source.write_bytes(self.original + b" owner edit")
        with patch.object(publisher, "publish_new") as publish:
            recovered = self.store.recover(preview["id"])
            publish.assert_not_called()
        self.assertEqual(recovered["status"], "conflict", recovered)
        self.assertEqual(recovered["receipt"]["error_code"], "source_conflict")
        self.assertEqual(output.read_bytes(), completed_bytes)
        self.assertEqual(self.source.read_bytes(), self.original + b" owner edit")

    def test_rejected_submission_cannot_be_previewed_or_later_accepted(self):
        task, token = self.text_task()
        submission = self.submit(token, {"replacement": "Declined"})
        rejected = self.store.review(task["id"], submission["id"], {"decision": "rejected"})
        self.assertEqual(rejected["status"], "rejected")
        self.assertIsNone(rejected["application"])
        self.assertEqual(self.store.review(task["id"], submission["id"], {"decision": "rejected"}), rejected)
        with self.assertRaises(StoreError):
            self.store.preview(task["id"], submission["id"], {})
        with self.assertRaises(StoreError):
            self.store.review(
                task["id"], submission["id"], {"decision": "accepted", "preview_id": str(uuid.uuid4())}
            )
        self.assertEqual(self.source.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
