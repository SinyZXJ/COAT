"""Real HTTP contracts shared by audio, text and structured-data tasks."""

import base64
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import uuid
import wave

from coat.server import make_server

ROOT = Path(__file__).resolve().parents[1]


def pcm():
    data = io.BytesIO()
    with wave.open(data, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x01\x00" * 8000)
    return data.getvalue()


class KernelHTTPTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".coat").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="http-v2-test-", dir=ROOT / ".coat")
        self.folder = Path(self.temp.name)
        self.server = make_server("127.0.0.1", 0, self.folder / "state")
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method, path, payload=None, *, owner=False, raw=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": "application/json"}
        if owner:
            headers["Authorization"] = "Bearer " + self.server.store.owner_token
        body = raw if raw is not None else (json.dumps(payload) if payload is not None else None)
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        content = response.read()
        result = (
            json.loads(content)
            if response.getheader("Content-Type", "").startswith("application/json")
            else content
        )
        status, response_headers = response.status, response.headers
        connection.close()
        return status, response_headers, result

    def test_three_domains_use_the_same_http_review_and_operation_protocol(self):
        raw_audio = pcm()
        audio_asset = {"media_type": "audio/wav", "data_base64": base64.b64encode(raw_audio).decode()}
        cases = [
            (
                "audio.record",
                {"bpm": 120, "beats_per_bar": 2, "bars": 1},
                {"guide.wav": audio_asset},
                {"take": "take.wav"},
                {"take.wav": audio_asset},
                raw_audio,
            ),
            (
                "text.replace",
                {"text": "Please clarify this sentence.", "max_length": 100},
                {},
                {"replacement": "A clear sentence. 文"},
                {},
                "A clear sentence. 文",
            ),
            (
                "json.fields",
                {
                    "fields": [
                        {"path": "/label", "value": "Door", "schema": {"type": "string", "maxLength": 40}},
                        {"path": "/open", "value": False, "schema": {"type": "boolean"}},
                    ]
                },
                {},
                {"values": {"/label": "Exit", "/open": True}},
                {},
                {"/label": "Exit", "/open": True},
            ),
        ]
        for kind, config, assets, result, submission_assets, expected in cases:
            with self.subTest(kind=kind):
                payload = {
                    "kind": kind,
                    "adapter_version": 1,
                    "title": "A small task",
                    "instructions": "Return this one piece",
                    "config": config,
                    "assets": assets,
                }
                status, _, task = self.request("POST", "/api/v2/owner/tasks", payload, owner=True)
                self.assertEqual(status, 201, task)
                token = task["guest_url"].rsplit("/", 1)[-1]
                status, _, shared = self.request("GET", f"/api/v2/guest/{token}")
                self.assertEqual(status, 200)
                self.assertEqual(shared["protocol_version"], 2)
                self.assertEqual(shared["kind"], kind)
                self.assertNotIn("source_binding", shared)
                self.assertNotIn("submissions", shared)
                for asset_id in assets:
                    status, _, content = self.request("GET", f"/api/v2/guest/{token}/assets/{asset_id}")
                    self.assertEqual(status, 200)
                    self.assertEqual(content, raw_audio)
                contributed = {
                    "submission_key": str(uuid.uuid4()),
                    "contributor": "Browser contributor",
                    "note": "Completed",
                    "result": result,
                    "assets": submission_assets,
                }
                status, _, submission = self.request(
                    "POST", f"/api/v2/guest/{token}/submissions", contributed
                )
                self.assertEqual(status, 201, submission)
                self.assertEqual(
                    self.request("POST", f"/api/v2/guest/{token}/submissions", contributed)[2], submission
                )
                base = f"/api/v2/owner/tasks/{task['id']}/submissions/{submission['id']}"
                self.assertEqual(self.request("POST", base + "/preview", {"options": {}})[0], 401)
                status, _, preview = self.request("POST", base + "/preview", {"options": {}}, owner=True)
                self.assertEqual(status, 200, preview)
                for item in preview["outputs"]:
                    self.assertFalse(Path(item["path"]).exists())
                decision = {"decision": "accepted", "preview_id": preview["id"]}
                status, _, reviewed = self.request("POST", base + "/review", decision, owner=True)
                self.assertEqual(status, 200, reviewed)
                self.assertEqual(reviewed["application"]["status"], "applied", reviewed)
                self.assertEqual(self.request("POST", base + "/review", decision, owner=True)[2], reviewed)
                output = Path(reviewed["application"]["outputs"][0]["path"])
                if kind == "audio.record":
                    self.assertEqual(output.read_bytes(), expected)
                elif kind == "text.replace":
                    self.assertEqual(output.read_text(encoding="utf-8"), expected)
                else:
                    exported = json.loads(output.read_text(encoding="utf-8"))
                    self.assertEqual(exported.get("values", exported), expected)
                status, _, operation = self.request(
                    "GET", f"/api/v2/owner/operations/{preview['id']}", owner=True
                )
                self.assertEqual(status, 200)
                self.assertEqual(operation["status"], "applied")
                self.assertEqual(self.request("GET", f"/api/v2/owner/operations/{preview['id']}")[0], 401)

    def test_bound_context_and_other_contributors_results_stay_private(self):
        source = self.folder / "private-project.md"
        source.write_bytes(b"SECRET-LEFT\nShared words\nSECRET-RIGHT")
        task = self.server.store.create_task(
            {
                "kind": "text.replace",
                "adapter_version": 1,
                "title": "One paragraph",
                "config": {},
                "assets": {},
            },
            binding={"path": str(source), "start": 12, "end": 24},
        )
        token = task["guest_url"].rsplit("/", 1)[-1]
        status, headers, shared = self.request("GET", f"/api/v2/guest/{token}")
        self.assertEqual(status, 200)
        self.assertEqual(shared["context"]["text"], "Shared words")
        for private in ("SECRET-LEFT", "SECRET-RIGHT", str(source), "source_binding"):
            self.assertNotIn(private, json.dumps(shared))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        payload = {
            "submission_key": str(uuid.uuid4()),
            "contributor": "Private person",
            "note": "PRIVATE-NOTE",
            "result": {"replacement": "PRIVATE-RESULT"},
            "assets": {},
        }
        status, _, submitted = self.request("POST", f"/api/v2/guest/{token}/submissions", payload)
        self.assertEqual(status, 201)
        self.assertNotIn("PRIVATE-", json.dumps(self.request("GET", f"/api/v2/guest/{token}")[2]))
        self.assertEqual(self.request("GET", f"/api/v2/owner/tasks/{task['id']}")[0], 401)
        self.assertEqual(
            self.request("GET", f"/api/v2/guest/{token}/assets/../../private-project.md")[0], 404
        )
        self.request("POST", f"/api/v2/owner/tasks/{task['id']}/revoke", {}, owner=True)
        self.assertEqual(self.request("GET", f"/api/v2/guest/{token}")[0], 410)
        self.assertEqual(self.request("POST", f"/api/v2/guest/{token}/submissions", payload)[0], 410)

    def test_http_cannot_bind_paths_or_select_uninstalled_code(self):
        base = {
            "kind": "text.replace",
            "adapter_version": 1,
            "title": "Test",
            "config": {"text": "Public content"},
            "assets": {},
        }
        for key in ("binding", "source_binding", "path"):
            status, _, error = self.request(
                "POST", "/api/v2/owner/tasks", {**base, key: "/private"}, owner=True
            )
            self.assertIn(status, (400, 403), error)
        for config in ({"path": "/etc/passwd"}, {"text": "hello", "output_path": "/tmp/overwrite"}):
            self.assertEqual(
                self.request("POST", "/api/v2/owner/tasks", {**base, "config": config}, owner=True)[0], 400
            )
        for kind, version in (("os.system", 1), ("text.replace", 999)):
            status, _, error = self.request(
                "POST", "/api/v2/owner/tasks", {**base, "kind": kind, "adapter_version": version}, owner=True
            )
            self.assertEqual(status, 400, error)
        duplicate = '{"kind":"text.replace","kind":"audio.record","title":"duplicate"}'
        self.assertEqual(self.request("POST", "/api/v2/owner/tasks", owner=True, raw=duplicate)[0], 400)


if __name__ == "__main__":
    unittest.main()
