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

from coat.server import MAX_BODY_BYTES, make_server

ROOT = Path(__file__).resolve().parents[1]


def audio():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
        writer.writeframes(b"\0\0" * 8000)
    return base64.b64encode(buffer.getvalue()).decode()


class ServerTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".coat").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="server-test-", dir=ROOT / ".coat")
        self.server = make_server("127.0.0.1", 0, self.temp.name)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method, path, payload=None, *, owner=False, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        head = dict(headers or {})
        if owner:
            head["Authorization"] = "Bearer " + self.server.store.owner_token
        body = None
        if payload is not None:
            body = json.dumps(payload)
            head["Content-Type"] = "application/json"
        connection.request(method, path, body, head)
        response = connection.getresponse()
        raw = response.read()
        output = (
            json.loads(raw) if response.getheader("Content-Type", "").startswith("application/json") else raw
        )
        result = response.status, dict(response.getheaders()), output
        connection.close()
        return result

    def create(self):
        status, _, task = self.request(
            "POST",
            "/api/v2/owner/tasks",
            {
                "kind": "audio.record",
                "adapter_version": 1,
                "title": "A phrase",
                "config": {"bpm": 120, "beats_per_bar": 2, "bars": 1},
                "assets": {"guide.wav": {"media_type": "audio/wav", "data_base64": audio()}},
            },
            owner=True,
        )
        self.assertEqual(status, 201)
        return task

    def test_auth_host_origin_and_private_binding(self):
        self.assertEqual(self.request("GET", "/api/v2/owner/tasks")[0], 401)
        self.assertEqual(self.request("GET", "/api/health", headers={"Host": "attacker.test"})[0], 403)
        self.assertEqual(
            self.request(
                "POST", "/api/v2/owner/demo", {}, owner=True, headers={"Origin": "https://evil.example"}
            )[0],
            403,
        )
        status, headers, value = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(value["local_only"])
        self.assertEqual(value["public_url"], f"http://127.0.0.1:{self.port}")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(
            self.request("POST", "/api/v2/owner/tasks", {"source_binding": {}}, owner=True)[0], 403
        )

    def test_public_https_proxy_health_and_same_origin_writes(self):
        self.server.store.public_url = "https://coat.example"
        self.server.allowed_hosts.add("coat.example")
        status, _, health = self.request("GET", "/api/health", headers={"Host": "coat.example"})
        self.assertEqual(status, 200)
        self.assertFalse(health["local_only"])
        self.assertTrue(health["bind_loopback"])
        self.assertEqual(health["public_url"], "https://coat.example")
        route = "/api/v2/owner/tasks"
        payload = {
            "kind": "audio.record",
            "adapter_version": 1,
            "title": "Through proxy",
            "config": {"bpm": 120, "beats_per_bar": 2, "bars": 1},
            "assets": {"guide.wav": {"media_type": "audio/wav", "data_base64": audio()}},
        }
        status, _, task = self.request(
            "POST",
            route,
            payload,
            owner=True,
            headers={"Host": "coat.example", "Origin": "https://coat.example"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(task["guest_url"].startswith("https://coat.example/c/"))
        for origin in ("http://coat.example", "https://other.example", "null"):
            self.assertEqual(
                self.request(
                    "POST", route, payload, owner=True, headers={"Host": "coat.example", "Origin": origin}
                )[0],
                403,
            )
        self.assertEqual(
            self.request(
                "POST",
                route,
                payload,
                owner=True,
                headers={"Host": "coat.example", "Sec-Fetch-Site": "cross-site"},
            )[0],
            403,
        )

    def test_full_guest_upload_owner_review_revoke(self):
        task = self.create()
        token = task["guest_url"].rsplit("/", 1)[-1]
        status, _, shared = self.request("GET", "/api/v2/guest/" + token)
        self.assertEqual(status, 200)
        self.assertNotIn("source_binding", shared)
        self.assertNotIn("submissions", shared)
        self.assertEqual(self.request("GET", f"/api/v2/guest/{token}/assets/guide.wav")[0], 200)
        payload = {
            "submission_key": str(uuid.uuid4()),
            "contributor": "Alice",
            "result": {"take": "take.wav", "timing": {"method": "test"}},
            "assets": {"take.wav": {"media_type": "audio/wav", "data_base64": audio()}},
        }
        route = f"/api/v2/guest/{token}/submissions"
        status, _, submission = self.request("POST", route, payload)
        self.assertEqual(status, 201)
        self.assertEqual(self.request("POST", route, payload)[2], submission)
        sid = submission["id"]
        base_route = f"/api/v2/owner/tasks/{task['id']}/submissions/{sid}"
        audio_route = base_route + "/assets/take.wav"
        self.assertEqual(self.request("GET", audio_route)[0], 401)
        self.assertEqual(self.request("GET", audio_route, owner=True)[0], 200)
        review_route = base_route + "/review"
        status, _, preview = self.request("POST", base_route + "/preview", {"options": {}}, owner=True)
        self.assertEqual(status, 200)
        decision = {"decision": "accepted", "preview_id": preview["id"]}
        status, _, reviewed = self.request("POST", review_route, decision, owner=True)
        self.assertEqual(status, 200)
        self.assertEqual(reviewed["application"]["status"], "applied")
        self.assertEqual(self.request("POST", review_route, decision, owner=True)[2], reviewed)
        self.request("POST", f"/api/v2/owner/tasks/{task['id']}/revoke", {}, owner=True)
        self.assertEqual(self.request("GET", f"/api/v2/guest/{token}/assets/guide.wav")[0], 410)
        self.assertEqual(self.request("POST", route, payload)[0], 410)

    def test_limits_invalid_audio_and_path_traversal(self):
        self.assertEqual(
            self.request(
                "POST",
                "/api/v2/owner/tasks",
                {},
                owner=True,
                headers={"Content-Length": str(MAX_BODY_BYTES + 1)},
            )[0],
            413,
        )
        self.assertEqual(
            self.request(
                "POST", "/api/v2/owner/tasks", {"title": "bad", "guide_wav_base64": "not audio"}, owner=True
            )[0],
            400,
        )
        self.assertEqual(self.request("GET", "/../../CONTRACT.md")[0], 404)
        self.assertEqual(self.request("GET", "/api/v2/guest/unknown")[0], 404)
        self.assertEqual(self.request("GET", "/api/owner/tasks", owner=True)[0], 410)


if __name__ == "__main__":
    unittest.main()
