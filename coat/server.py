"""Small authenticated HTTP server; no public relay or DAW remote control."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
from pathlib import Path
import re
import socket
from urllib.parse import urlsplit

from . import __version__
from .store import Store, StoreError
from .contracts import AdapterError


MAX_BODY_BYTES = 40 * 1024 * 1024
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _is_loopback(hostname):
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return hostname == "localhost" or bool(hostname and hostname.endswith(".localhost"))


class CoatHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_close(self):
        super().server_close()
        if getattr(self, "owns_store", False):
            self.store.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "COAT/" + __version__
    sys_version = ""

    def log_message(self, format, *args):
        # Request paths contain bearer capabilities, so never log them.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    @property
    def store(self):
        return self.server.store

    def _headers(self, status, content_type, length):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "microphone=(self), camera=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()

    def _json(self, value, status=200):
        data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self._headers(status, "application/json; charset=utf-8", len(data))
        self.wfile.write(data)

    def _file(self, path, content_type=None):
        path = Path(path)
        if not path.is_file():
            raise StoreError("File not found.", "not_found", 404)
        data = path.read_bytes()
        self._headers(200, content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream", len(data))
        self.wfile.write(data)

    def _guard(self, *, write=False):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in self.server.allowed_hosts:
            raise StoreError("Unrecognized request host.", "invalid_host", 403)
        if write:
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlsplit(origin)
                if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != hosts[0].lower() or parsed.path or parsed.query or parsed.fragment or parsed.username:
                    raise StoreError("Browser writes must come from the same origin.", "invalid_origin", 403)
                public = urlsplit(self.store.public_url)
                if parsed.netloc.lower() == public.netloc.lower() and parsed.scheme != public.scheme:
                    raise StoreError("Browser writes must use the configured origin.", "invalid_origin", 403)
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                raise StoreError("Cross-site writes are not allowed.", "invalid_origin", 403)

    def _owner(self):
        value = self.headers.get("Authorization", "")
        if not value.startswith("Bearer ") or not self.store.check_owner(value[7:]):
            raise StoreError("Owner authorization is required.", "unauthorized", 401)

    def _body(self):
        if self.headers.get("Transfer-Encoding"):
            raise StoreError("Chunked uploads are not supported.", "invalid_body", 400)
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1:
            raise StoreError("A single Content-Length is required.", "length_required", 411)
        try:
            length = int(lengths[0])
        except ValueError:
            raise StoreError("Invalid Content-Length.", "invalid_body")
        if length < 0 or length > MAX_BODY_BYTES:
            raise StoreError("Request exceeds the 40 MiB limit.", "body_too_large", 413)
        if length == 0:
            return {}
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise StoreError("Use application/json.", "unsupported_media_type", 415)
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise StoreError("The request body was interrupted.", "invalid_body")
        try:
            result = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise StoreError("The request body must be valid finite JSON.", "invalid_json")
        if not isinstance(result, dict):
            raise StoreError("The request body must be a JSON object.", "invalid_json")
        return result

    def _dispatch(self, write=False):
        self._guard(write=write)
        path = urlsplit(self.path).path
        if path.startswith("/api/v2/owner/"):
            self._owner()
        if not write:
            if path == "/api/health":
                bound_host = self.server.server_address[0]
                advertised_host = urlsplit(self.store.public_url).hostname
                return self._json({"name": "COAT", "version": __version__,
                    "local_only": _is_loopback(advertised_host),
                    "bind_loopback": _is_loopback(bound_host), "public_url": self.store.public_url})
            if path == "/api/v2/owner/adapters":
                return self._json({"adapters": self.store.registry.describe(), "protocol_version": 2})
            if path == "/api/v2/owner/tasks":
                return self._json({"tasks": self.store.list_tasks()})
            match = re.fullmatch(r"/api/v2/owner/tasks/([a-f0-9-]+)", path)
            if match:
                return self._json(self.store.get_task(match[1]))
            match = re.fullmatch(r"/api/v2/owner/tasks/([a-f0-9-]+)/assets/([A-Za-z0-9._-]+)", path)
            if match:
                return self._file(*self.store.task_asset(match[2], task_id=match[1]))
            match = re.fullmatch(r"/api/v2/owner/tasks/([a-f0-9-]+)/submissions/([a-f0-9-]+)/assets/([A-Za-z0-9._-]+)", path)
            if match:
                return self._file(*self.store.submission_asset(match[1], match[2], match[3]))
            match = re.fullmatch(r"/api/v2/owner/operations/([a-f0-9-]+)", path)
            if match:
                return self._json(self.store.get_operation(match[1]))
            match = re.fullmatch(r"/api/v2/guest/([A-Za-z0-9_-]+)(?:/assets/([A-Za-z0-9._-]+))?", path)
            if match:
                if match[2]:
                    return self._file(*self.store.task_asset(match[2], token=match[1]))
                return self._json(self.store.get_guest_task(match[1]))
            if path == "/" or re.fullmatch(r"/c/[A-Za-z0-9_-]{40,64}", path):
                return self._file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            # Serve only immediate, code-owned JS/CSS assets, never arbitrary paths.
            name = path.removeprefix("/")
            static = WEB_DIR / name
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(?:js|css)", name):
                return self._file(static, "text/javascript; charset=utf-8" if static.suffix == ".js" else "text/css; charset=utf-8")
        else:
            payload = self._body()
            if path == "/api/v2/owner/tasks":
                if {"source_binding", "binding"} & set(payload):
                    raise StoreError("Source bindings can only be created by the local CLI or SDK.", "local_binding_only", 403)
                return self._json(self.store.create_task(payload), 201)
            if path == "/api/v2/owner/demo":
                from .examples import create_demo
                if set(payload) - {"kind"}:
                    raise StoreError("Use kind to select a demo.")
                return self._json(create_demo(self.store, payload.get("kind", "text.replace")), 201)
            match = re.fullmatch(r"/api/v2/owner/tasks/([a-f0-9-]+)/revoke", path)
            if match:
                return self._json(self.store.revoke_task(match[1]))
            match = re.fullmatch(r"/api/v2/owner/tasks/([a-f0-9-]+)/submissions/([a-f0-9-]+)/(preview|review)", path)
            if match:
                if match[3] == "preview":
                    if set(payload) - {"options"}:
                        raise StoreError("Preview accepts an options object.")
                    return self._json(self.store.preview(match[1], match[2], payload.get("options", {})))
                return self._json(self.store.review(match[1], match[2], payload))
            match = re.fullmatch(r"/api/v2/owner/operations/([a-f0-9-]+)/recover", path)
            if match:
                if payload:
                    raise StoreError("Recovery uses the saved plan; no overrides are accepted.")
                return self._json(self.store.recover(match[1]))
            match = re.fullmatch(r"/api/v2/guest/([A-Za-z0-9_-]+)/submissions", path)
            if match:
                return self._json(self.store.submit(match[1], payload), 201)
        if path.startswith("/api/owner/") or path.startswith("/api/guest/"):
            raise StoreError("COAT now uses protocol v2. Original v1 data is preserved; create a new invitation.", "protocol_retired", 410)
        raise StoreError("Route not found.", "not_found", 404)

    def _handle(self, write=False):
        try:
            self._dispatch(write)
        except (StoreError, AdapterError) as exc:
            self._json({"error": str(exc), "code": exc.code}, exc.status)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (TimeoutError, socket.timeout):
            try:
                self._json({"error": "Request timed out.", "code": "request_timeout"}, 408)
            except OSError:
                pass
        except Exception:
            # Do not disclose local paths or Python tracebacks to capability holders.
            self._json({"error": "The server could not complete this request.", "code": "internal_error"}, 500)

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle(True)

    def do_OPTIONS(self):
        self._json({"error": "Cross-origin access is not enabled.", "code": "method_not_allowed"}, 405)

    def send_error(self, code, message=None, explain=None):
        self._json({"error": "The HTTP request could not be handled.", "code": "http_error"}, code)


def make_server(host="127.0.0.1", port=8765, data_dir=".coat", public_url=None, *, store=None):
    server = CoatHTTPServer((host, port), Handler)
    effective_port = server.server_address[1]
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    origin = public_url or f"http://{display_host}:{effective_port}"
    server.store = store or Store(data_dir, origin)
    server.owns_store = store is None
    public_host = urlsplit(server.store.public_url).netloc.lower()
    server.allowed_hosts = {public_host, f"127.0.0.1:{effective_port}", f"localhost:{effective_port}", f"{host}:{effective_port}"}
    return server


def serve(host="127.0.0.1", port=8765, data_dir=".coat", public_url=None):
    server = make_server(host, port, data_dir, public_url)
    print(f"COAT owner: {server.store.public_url}/#owner={server.store.owner_token}", flush=True)
    print("Private owner URL — do not share. Guest links are created per task.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
