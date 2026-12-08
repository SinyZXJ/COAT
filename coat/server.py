"""ASGI transport. The public app has no owner routes, even with an owner token."""

from __future__ import annotations

import ipaddress
import json
import logging
from pathlib import Path
import re
import socket
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse
from starlette.routing import Route
import uvicorn

from . import __version__
from .contracts import AdapterError
from .paths import web_directory
from .store import Store, StoreError
from .sources import Sources
from .kernel.uploads import CHUNK_BYTES

MAX_BODY_BYTES = 40 * 1024 * 1024
WEB_DIR = web_directory()
log = logging.getLogger("coat")


def _is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or bool(host and host.endswith(".localhost"))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


async def body(request, *, binary=False):
    limit = CHUNK_BYTES if binary else MAX_BODY_BYTES
    lengths = request.headers.getlist("content-length")
    if len(lengths) > 1:
        raise StoreError("Use one Content-Length header.", "invalid_body")
    if lengths:
        try:
            length = int(lengths[0])
        except ValueError:
            raise StoreError("Invalid Content-Length.", "invalid_body")
        if length < 0:
            raise StoreError("Invalid Content-Length.", "invalid_body")
        if length > limit:
            raise StoreError("Request exceeds its size limit.", "body_too_large", 413)
    if not binary and request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise StoreError("Use application/json.", "unsupported_media_type", 415)
    data = bytearray()
    async for block in request.stream():
        data.extend(block)
        if len(data) > limit:
            raise StoreError("Request exceeds its size limit.", "body_too_large", 413)
    if binary:
        return bytes(data)
    try:
        result = json.loads(
            data or b"{}",
            object_pairs_hook=_unique_object,
            parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)),
        )
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (ValueError, RecursionError, UnicodeError):
        raise StoreError("The request must contain a finite JSON object.", "invalid_json")


def make_app(store, *, role="guest", allowed_hosts=None, root=None, connections=None, bind_loopback=True):
    allowed_hosts = allowed_hosts if allowed_hosts is not None else set()
    sources = Sources(store, root or Path.home())

    def connection_status():
        state = (
            connections.describe()
            if connections
            else {"mode": "custom", "status": "ready", "url": store.public_url, "message": ""}
        )
        if state["status"] == "ready" and state["url"]:
            store.public_url = state["url"]
        return state

    def dispatch(request, payload):
        path = request.url.path
        method = request.method
        owner = path.startswith("/api/v2/owner/")
        if owner:
            if role == "guest":
                raise StoreError("Route not found.", "not_found", 404)
            authorization = request.headers.get("authorization", "")
            if not authorization.startswith("Bearer ") or not store.check_owner(authorization[7:]):
                raise StoreError("Owner authorization is required.", "unauthorized", 401)
        elif role == "owner" and path.startswith("/api/v2/guest/"):
            raise StoreError("Use the invitation address.", "not_found", 404)
        if path == "/api/health" and method == "GET":
            state = connection_status()
            value = {
                "name": "COAT",
                "version": __version__,
                "role": role,
                "local_only": _is_loopback(urlsplit(store.public_url).hostname),
                "bind_loopback": bind_loopback,
            }
            if role != "guest":
                value.update(public_url=store.public_url, connection=state)
            return value
        if owner:
            suffix = path.removeprefix("/api/v2/owner/")
            if suffix == "adapters" and method == "GET":
                return {
                    "adapters": store.registry.describe(),
                    "protocol_version": 2,
                    "workflows": store.registry.file_workflows(),
                    "unavailable": store.registry.extension_errors,
                }
            if suffix == "tasks":
                if method == "GET":
                    tasks = store.list_tasks()
                    for task in tasks:
                        task.pop("source_binding", None)
                    return {"tasks": tasks}
                if method == "POST":
                    return JSONResponse(store.create_task(payload), 201)
            if suffix == "sources" and method == "GET":
                return sources.browse(request.query_params.get("path"))
            if suffix == "sources/inspect" and method == "POST":
                return sources.inspect(payload.get("path"), payload.get("extension"))
            if suffix == "sources/tasks" and method == "POST":
                return JSONResponse(sources.create(payload), 201)
            if suffix == "sources/image" and method == "GET":
                path = sources.path(request.query_params.get("path"))
                from .adapters.annotations import dimensions

                _, _, media = dimensions(path.read_bytes())
                return FileResponse(path, media_type=media)
            if suffix == "connection":
                if method == "GET":
                    return connection_status()
                if method == "POST" and connections:
                    if payload.get("action") == "stop":
                        return connections.stop()
                    value = connections.start(payload.get("mode", "remote"), payload.get("url"))
                    connection_status()
                    return value
            if suffix == "compositions" and method == "POST":
                return store.collaboration.preview(payload.get("selections"))
            if suffix == "demo" and method == "POST":
                from .examples import create_demo

                return JSONResponse(create_demo(store, payload.get("kind", "text.replace")), 201)
            if match := re.fullmatch(r"tasks/([a-f0-9-]+)", suffix):
                if method == "GET":
                    return store.get_task(match[1])
            if match := re.fullmatch(r"tasks/([a-f0-9-]+)/revoke", suffix):
                if method == "POST":
                    return store.revoke_task(match[1])
            if match := re.fullmatch(r"tasks/([a-f0-9-]+)/invitations", suffix):
                if method == "POST":
                    return store.collaboration.invite(match[1], payload.get("label", ""))
            if match := re.fullmatch(r"invitations/([a-f0-9-]+)/revoke", suffix):
                if method == "POST":
                    return store.collaboration.revoke(match[1])
            if match := re.fullmatch(r"tasks/([a-f0-9-]+)/assets/([A-Za-z0-9._-]+)", suffix):
                if method == "GET":
                    path, media = store.task_asset(match[2], task_id=match[1])
                    return FileResponse(path, media_type=media)
            if match := re.fullmatch(
                r"tasks/([a-f0-9-]+)/submissions/([a-f0-9-]+)/assets/([A-Za-z0-9._-]+)", suffix
            ):
                if method == "GET":
                    path, media = store.submission_asset(match[1], match[2], match[3])
                    return FileResponse(path, media_type=media)
            if match := re.fullmatch(r"tasks/([a-f0-9-]+)/submissions/([a-f0-9-]+)/(preview|review)", suffix):
                if method == "POST":
                    return (
                        store.preview(match[1], match[2], payload.get("options", {}))
                        if match[3] == "preview"
                        else store.review(match[1], match[2], payload)
                    )
            if match := re.fullmatch(r"operations/([a-f0-9-]+)(?:/(accept|recover|open))?", suffix):
                if method == "GET" and not match[2]:
                    return store.get_operation(match[1])
                if method == "POST":
                    if match[2] == "accept":
                        return store.collaboration.accept(match[1])
                    if match[2] == "recover":
                        return store.recover(match[1])
                    if match[2] == "open":
                        return sources.open_output(match[1], payload.get("index", 0))
        if match := re.fullmatch(r"/api/v2/guest/([A-Za-z0-9_-]+)(?:/(.*))?", path):
            token, suffix = match[1], match[2]
            if suffix is None and method == "GET":
                return store.get_guest_task(token)
            if suffix == "receipts" and method == "GET":
                return {"receipts": store.collaboration.guest_receipts(token)}
            if suffix == "submissions" and method == "POST":
                return JSONResponse(store.submit(token, payload), 201)
            if suffix == "uploads" and method == "POST":
                return JSONResponse(store.uploads.create(token, payload), 201)
            if asset := re.fullmatch(r"assets/([A-Za-z0-9._-]+)", suffix or ""):
                if method == "GET":
                    path, media = store.task_asset(asset[1], token=token)
                    return FileResponse(path, media_type=media)
            if upload := re.fullmatch(r"uploads/([a-f0-9-]+)(?:/(complete))?", suffix or ""):
                if method == "GET" and not upload[2]:
                    return store.uploads.status(token, upload[1])
                if method == "PUT" and not upload[2]:
                    try:
                        offset = int(request.headers.get("upload-offset", "-1"))
                    except ValueError:
                        raise StoreError("Upload-Offset must be an integer.")
                    return store.uploads.put(token, upload[1], offset, payload)
                if method == "POST" and upload[2]:
                    return store.uploads.finish(token, upload[1])
        if method in ("GET", "HEAD"):
            if path == "/" or re.fullmatch(r"/c/[A-Za-z0-9_-]{40,64}", path):
                return FileResponse(WEB_DIR / "index.html", media_type="text/html")
            name = path.removeprefix("/")
            if (
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(?:js|css|svg|png|woff2)", name)
                and (WEB_DIR / name).is_file()
            ):
                return FileResponse(WEB_DIR / name)
        if path.startswith(("/api/owner/", "/api/guest/")):
            raise StoreError("This API version has been retired.", "protocol_retired", 410)
        raise StoreError("Route not found.", "not_found", 404)

    async def endpoint(request: Request):
        try:
            connection_status()
            host = request.headers.get("host", "").lower()
            hosts = allowed_hosts | {urlsplit(store.public_url).netloc.lower()}
            if len(request.headers.getlist("host")) != 1 or host not in hosts:
                raise StoreError("Unrecognized request host.", "invalid_host", 403)
            if request.method not in ("GET", "HEAD"):
                origin = request.headers.get("origin")
                public = urlsplit(store.public_url)
                if origin:
                    parsed = urlsplit(origin)
                    if (
                        parsed.scheme not in ("http", "https")
                        or parsed.netloc.lower() != host
                        or parsed.path
                        or parsed.query
                        or parsed.fragment
                        or parsed.username
                    ):
                        raise StoreError(
                            "Browser writes must come from the same origin.", "invalid_origin", 403
                        )
                    if host == public.netloc.lower() and parsed.scheme != public.scheme:
                        raise StoreError("Use the configured origin.", "invalid_origin", 403)
                if request.headers.get("sec-fetch-site") == "cross-site":
                    raise StoreError("Cross-origin access is not enabled.", "invalid_origin", 403)
            # Reject public owner routes before reading their bodies.
            if role == "guest" and request.url.path.startswith("/api/v2/owner/"):
                raise StoreError("Route not found.", "not_found", 404)
            payload = (
                await body(request, binary=request.method == "PUT")
                if request.method in ("POST", "PUT")
                else None
            )
            result = await run_in_threadpool(dispatch, request, payload)
            response = result if isinstance(result, (FileResponse, JSONResponse)) else JSONResponse(result)
        except (StoreError, AdapterError) as exc:
            response = JSONResponse({"error": str(exc), "code": exc.code}, exc.status)
        except (ValueError, OSError) as exc:
            response = JSONResponse(
                {
                    "error": str(exc) if role != "guest" else "The request could not be completed.",
                    "code": "invalid_request",
                },
                400,
            )
        except Exception:
            log.exception("Request failed (path and capabilities omitted)")
            response = JSONResponse(
                {"error": "The server could not complete this request.", "code": "internal_error"}, 500
            )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "microphone=(self), camera=()",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            }
        )
        return response

    return Starlette(
        routes=[Route("/{path:path}", endpoint, methods=["GET", "HEAD", "POST", "PUT", "OPTIONS"])]
    )


class Server:
    """A small embeddable Uvicorn host, also used by integration environments."""

    def __init__(
        self,
        host,
        port,
        data_dir,
        public_url=None,
        *,
        store=None,
        role="combined",
        root=None,
        connections=None,
        certfile=None,
        keyfile=None,
    ):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        self.socket = socket.socket(family, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind((host, port))
        self.socket.listen(128)
        self.server_address = self.socket.getsockname()
        display = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        origin = public_url or f"http://{display}:{self.server_address[1]}"
        self.store = store or Store(data_dir, origin)
        self.owns_store = store is None
        self.allowed_hosts = {
            urlsplit(origin).netloc.lower(),
            f"localhost:{self.server_address[1]}",
            f"127.0.0.1:{self.server_address[1]}",
            f"{host}:{self.server_address[1]}",
        }
        self.app = make_app(
            self.store,
            role=role,
            allowed_hosts=self.allowed_hosts,
            root=root,
            connections=connections,
            bind_loopback=_is_loopback(host),
        )
        config = uvicorn.Config(
            self.app,
            log_level="warning",
            access_log=False,
            proxy_headers=False,
            lifespan="off",
            timeout_keep_alive=10,
            limit_concurrency=100,
            ssl_certfile=certfile,
            ssl_keyfile=keyfile,
        )
        self.runtime = uvicorn.Server(config)

    def serve_forever(self):
        self.runtime.run(sockets=[self.socket])

    def shutdown(self):
        self.runtime.should_exit = True

    def server_close(self):
        self.socket.close()
        if self.owns_store:
            self.store.close()


def make_server(host="127.0.0.1", port=8765, data_dir=".coat", public_url=None, **options):
    return Server(host, port, data_dir, public_url, **options)


def serve(host="127.0.0.1", port=8765, data_dir=".coat", public_url=None):
    # Explicit legacy CLI server, kept for existing automation. New users use coat start.
    server = make_server(host, port, data_dir, public_url)
    print(
        f"COAT owner: http://127.0.0.1:{server.server_address[1]}/#owner={server.store.owner_token}",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()
