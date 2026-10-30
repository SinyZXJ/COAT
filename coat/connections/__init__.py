"""Connection lifecycle: COAT owns its foreground tunnel, never global tailnet settings."""

from dataclasses import asdict, dataclass
import json
import shutil
import subprocess
import threading
from urllib.parse import urlsplit


@dataclass
class ConnectionState:
    mode: str = "remote"
    status: str = "stopped"
    url: str | None = None
    message: str = ""


class Connections:
    def __init__(self, guest_port, *, local_url=None):
        self.guest_port = guest_port
        self.local_url = local_url
        self.state = ConnectionState()
        self.process = None
        self._lock = threading.RLock()
        self._generation = 0

    def describe(self):
        with self._lock:
            if self.process and self.process.poll() is not None and self.state.status == "ready":
                self.state = ConnectionState(
                    "remote",
                    "disconnected",
                    None,
                    "The Tailscale connection stopped. Reconnect to share again.",
                )
            return asdict(self.state)

    def start(self, mode="remote", url=None):
        with self._lock:
            if self.process and self.process.poll() is None and self.state.mode == mode:
                return self.describe()
            if self.process and self.process.poll() is None:
                self.stop()
            if mode in ("lan", "custom"):
                candidate = url or self.local_url
                parsed = urlsplit(candidate or "")
                if (
                    parsed.scheme not in ("http", "https")
                    or not parsed.hostname
                    or parsed.path
                    or parsed.query
                    or parsed.fragment
                    or parsed.username
                ):
                    raise ValueError("Provide an HTTP(S) origin without a path or credentials.")
                if mode == "custom" and parsed.scheme != "https":
                    raise ValueError("An external entry must use HTTPS.")
                self.state = ConnectionState(mode, "ready", candidate.rstrip("/"))
                return self.describe()
            if mode != "remote":
                raise ValueError("Choose remote, lan or custom.")
            executable = shutil.which("tailscale")
            if executable is None:
                self.state = ConnectionState(
                    "remote", "setup_required", None, "Install Tailscale, sign in, then reconnect."
                )
                return self.describe()
            status = self._json([executable, "status", "--json"])
            if status.get("BackendState") != "Running":
                self.state = ConnectionState(
                    "remote", "setup_required", None, "Sign in to Tailscale, then reconnect."
                )
                return self.describe()
            dns = status.get("Self", {}).get("DNSName", "").rstrip(".")
            if not dns:
                raise ValueError("Enable MagicDNS for this Tailscale device.")
            existing = self._json([executable, "serve", "status", "--json"])
            used = {str(k).rsplit(":", 1)[-1] for k in existing.get("TCP", {})}
            used |= {str(k).rsplit(":", 1)[-1] for k in existing.get("Web", {})}
            port = next((p for p in (443, 8443, 10000) if str(p) not in used), None)
            if port is None:
                raise ValueError(
                    "The available Tailscale HTTPS ports are already in use. Configure a custom HTTPS entry."
                )
            self._generation += 1
            generation = self._generation
            self.state = ConnectionState("remote", "connecting", None, "Starting the shared connection…")
            self.process = subprocess.Popen(
                [executable, "funnel", "--https=" + str(port), str(self.guest_port)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            public = "https://" + dns + (":" + str(port) if port != 443 else "")
            threading.Thread(target=self._watch, args=(self.process, public, generation), daemon=True).start()
            return self.describe()

    @staticmethod
    def _json(command):
        result = subprocess.run(command, capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise ValueError(
                "Tailscale could not read its connection settings. Check the local service and permissions."
            )
        return json.loads(result.stdout or "{}")

    def _watch(self, process, public, generation):
        for line in process.stdout:
            with self._lock:
                if generation != self._generation:
                    break
                # Tailscale owns its interactive consent URL. No task tokens enter this log.
                if "https://login.tailscale.com/" in line:
                    words = line.split()
                    consent = next((w for w in words if w.startswith("https://login.tailscale.com/")), "")
                    self.state = ConnectionState(
                        "remote", "setup_required", None, "Enable Funnel in Tailscale: " + consent
                    )
                elif "Available on the internet" in line:
                    self.state = ConnectionState("remote", "ready", public)
                elif "sudo tailscale set --operator=" in line:
                    self.state = ConnectionState(
                        "remote",
                        "setup_required",
                        None,
                        'Tailscale needs local permission. Run sudo tailscale set --operator="$USER" '
                        "in a terminal, then reconnect.",
                    )
                elif "error" in line.lower() or "denied" in line.lower():
                    self.state = ConnectionState("remote", "failed", None, line.strip()[:500])
        with self._lock:
            if generation == self._generation and self.state.status not in (
                "setup_required",
                "failed",
                "stopped",
            ):
                self.state = ConnectionState(
                    "remote", "disconnected", None, "The shared connection stopped. Reconnect when ready."
                )

    def stop(self):
        with self._lock:
            self._generation += 1
            process, self.process = self.process, None
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            self.state = ConnectionState(status="stopped")
            return self.describe()
