"""One command opens the local host; invitation URLs power remote contributors."""

import argparse
import json
from pathlib import Path
import signal
import socket
import sys
import threading
import webbrowser

from .paths import data_directory
from .store import Store
from .server import make_server
from .connections import Connections
from .client import Client


def lan_address():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))
        return sock.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())
    finally:
        sock.close()


def start(args):
    data = args.data_dir or data_directory()
    root = Path(args.path or ".").expanduser().resolve(strict=True)
    initial = str(root) if root.is_file() else None
    if root.is_file():
        root = root.parent
    if args.extensions is not None:
        directory = args.extensions.expanduser().resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("--extensions requires a directory of trusted installed packages.")
        sys.path.append(str(directory))
    store = Store(data)
    guest = make_server(
        "0.0.0.0",
        args.guest_port,
        data,
        store=store,
        role="guest",
        root=root,
        certfile=args.cert,
        keyfile=args.key,
    )
    guest_port = guest.server_address[1]
    local_url = args.lan_url or f"{'https' if args.cert else 'http'}://{lan_address()}:{guest_port}"
    guest.allowed_hosts.add(local_url.split("://", 1)[1])
    connections = Connections(guest_port, local_url=local_url)
    # A local HTTP listener remains available for Funnel when LAN uses its own TLS certificate.
    tunnel = None
    if args.cert:
        tunnel = make_server("127.0.0.1", 0, data, store=store, role="guest", root=root)
        connections.guest_port = tunnel.server_address[1]
    owner = make_server(
        "127.0.0.1", args.port, data, store=store, role="owner", root=root, connections=connections
    )
    directory = Path(data)
    directory.mkdir(parents=True, exist_ok=True)
    owner_url = f"http://127.0.0.1:{owner.server_address[1]}"
    state = {
        "pid": __import__("os").getpid(),
        "owner_url": owner_url,
        "guest_port": guest_port,
        "root": str(root),
        "initial_source": initial,
    }
    state_path = directory / "runtime.json"
    state_path.write_text(json.dumps(state))
    state_path.chmod(0o600)
    store.collaboration.resume()
    store.uploads.prune()
    threads = []
    for server in (guest, tunnel):
        if server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append((server, thread))
    if args.share:
        connections.start("remote")
    if args.lan:
        connections.start("lan")
    private = owner_url + "/#owner=" + store.owner_token
    if initial:
        from urllib.parse import quote

        private += "&source=" + quote(initial)
    print("COAT: " + private, flush=True)
    print("Keep this window open while collaborating. Copy the guest link from the workspace.", flush=True)
    print("The owner address above is private to this computer.", flush=True)
    if not args.no_browser:
        webbrowser.open(private)

    def stop(*_):
        owner.shutdown()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        owner.serve_forever()
    finally:
        connections.stop()
        for server, thread in threads:
            server.shutdown()
            thread.join(timeout=15)
            server.server_close()
        owner.server_close()
        store.close()
        state_path.unlink(missing_ok=True)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["start"]
    elif Path(argv[0]).is_absolute() and Path(argv[0]).exists():
        # Explorer passes an absolute path when a file or folder is dropped on coat.exe.
        argv = ["start", *argv]
    if argv[0] not in ("start", "open", "contribute", "--help", "-h", "--version"):
        from .__main__ import main as legacy

        return legacy(argv)
    parser = argparse.ArgumentParser(prog="coat", description="Invite someone into your work.")
    from . import __version__

    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "open"):
        launch = commands.add_parser(name, help="Open a local workspace")
        launch.add_argument("path", nargs="?")
        launch.add_argument("--data-dir", type=Path)
        launch.add_argument(
            "--extensions", type=Path, help="Load trusted Python packages installed in this directory"
        )
        launch.add_argument("--port", type=int, default=8765)
        launch.add_argument("--guest-port", type=int, default=8766)
        launch.add_argument("--no-browser", action="store_true")
        launch.add_argument("--share", action="store_true", help="Start the remote Funnel entry")
        launch.add_argument("--lan", action="store_true", help="Use the local network entry")
        launch.add_argument(
            "--lan-url", help="LAN origin, matching the certificate hostname when using HTTPS"
        )
        launch.add_argument("--cert", help="Trusted LAN TLS certificate")
        launch.add_argument("--key", help="LAN TLS private key")
    submit = commands.add_parser("contribute", help="Submit through a remote invitation")
    submit.add_argument("invitation")
    submit.add_argument("--result", type=Path, required=True)
    submit.add_argument("--name", required=True)
    submit.add_argument("--key", required=True)
    submit.add_argument(
        "--asset",
        action="append",
        default=[],
        help="NAME=PATH; upload IDs are derived from the submission key",
    )
    args = parser.parse_args(argv)
    try:
        if args.command in ("start", "open"):
            if bool(args.cert) != bool(args.key):
                parser.error("Provide both --cert and --key.")
            start(args)
        else:
            import mimetypes
            import uuid

            with Client(args.invitation) as client:
                assets = {}
                for spec in args.asset:
                    name, path = spec.split("=", 1)
                    upload_id = str(uuid.uuid5(uuid.UUID(args.key), name))
                    assets[name] = client.upload(
                        path, mimetypes.guess_type(path)[0] or "application/octet-stream", upload_id=upload_id
                    )
                print(
                    json.dumps(
                        client.submit(
                            json.loads(args.result.read_text()), args.name, key=args.key, assets=assets
                        )
                    )
                )
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print("COAT: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
