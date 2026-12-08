"""Each participant has a separate container and real Chromium profile."""

import base64
import json
import math
import ipaddress
import shutil
import socket
from urllib.parse import urlsplit
from pathlib import Path
import ssl
import struct
import subprocess
import sys
import time
import wave

import httpx
from playwright.sync_api import sync_playwright
from coat.client import Client


def make_audio(path, frequency):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(
            b"".join(
                struct.pack("<h", round(8000 * math.sin(2 * math.pi * frequency * i / 48000)))
                for i in range(48000 * 5)
            )
        )


def main(spec):
    transport = {}
    if spec.get("public"):
        origin = urlsplit(spec["url"])
        assert origin.scheme == "https"
        assert not Path("/tls/ca.crt").exists()
        assert shutil.which("tailscale") is None
        addresses = {r[4][0] for r in socket.getaddrinfo(origin.hostname, origin.port or 443)}
        assert addresses and all(ipaddress.ip_address(a).is_global for a in addresses)
        with httpx.Client(base_url=f"{origin.scheme}://{origin.netloc}", trust_env=False) as public:
            assert public.get("/api/v2/owner/tasks").status_code == 404
            shared = public.get("/api/v2/guest/" + origin.path.rsplit("/", 1)[-1])
            shared.raise_for_status()
            assert "PRIVATE_SENTINEL" not in shared.text
        transport = {"public_dns_addresses": True, "tailscale_client": False, "owner_routes": 404}
    if spec.get("agent"):
        with Client(
            spec["url"],
            verify=ssl.create_default_context(cafile="/tls/ca.crt")
            if Path("/tls/ca.crt").is_file()
            else True,
        ) as client:
            for attempt in range(8):
                try:
                    result = client.submit(spec["result"], spec["name"], key=spec["key"])
                    return {"receipt": result, "actor": "programmatic agent", "attempts": attempt + 1}
                except (httpx.TransportError, RuntimeError):
                    if attempt == 7:
                        raise
                    time.sleep(1)
    # Trust only this environment's CA. Do not disable certificate validation.
    ca = Path("/usr/local/share/ca-certificates/coat-scenario.crt")
    if Path("/tls/ca.crt").is_file() and not ca.exists():
        ca.write_bytes(Path("/tls/ca.crt").read_bytes())
        subprocess.run(["update-ca-certificates"], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["mkdir", "-p", str(Path.home() / ".pki/nssdb")], check=True)
        subprocess.run(
            ["certutil", "-N", "--empty-password", "-d", "sql:" + str(Path.home() / ".pki/nssdb")],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "certutil",
                "-A",
                "-n",
                "COAT scenario",
                "-t",
                "C,,",
                "-i",
                "/tls/ca.crt",
                "-d",
                "sql:" + str(Path.home() / ".pki/nssdb"),
            ],
            check=True,
        )
    audio = Path("/tmp/take.wav")
    make_audio(audio, spec.get("frequency", 440))
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[
                "--no-sandbox",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                "--use-file-for-fake-audio-capture=" + str(audio),
            ]
        )
        context = browser.new_context(permissions=["microphone"], viewport={"width": 1100, "height": 850})
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        response = page.goto(spec["url"], wait_until="networkidle", timeout=60000)
        if spec.get("public"):
            assert page.evaluate("window.isSecureContext")
            security = response.security_details()
            transport.update(secure_context=True, tls=security["protocol"], issuer=security["issuer"])
        page.locator("#name").wait_for(timeout=30000)
        kind = spec["kind"]
        result = spec.get("result", {})
        if kind == "text.replace":
            page.get_by_role("textbox", name="Your revision", exact=True).fill(result["replacement"])
        elif kind in ("json.fields", "csv.cells", "subtitle.cues"):
            for index, value in enumerate(result["values"].values()):
                control = page.locator("#f" + str(index))
                if isinstance(value, bool):
                    control.set_checked(value)
                elif control.evaluate("(e)=>e.tagName") == "SELECT":
                    control.select_option(label=str(value))
                else:
                    control.fill(str(value))
        elif kind == "image.annotate":
            for index, annotation in enumerate(result["annotations"]):
                page.get_by_role("button", name="Add region").click()
                for key in ("x", "y", "width", "height"):
                    control = page.locator(f'[data-index="{index}"][data-coordinate="{key}"]')
                    control.fill(str(annotation[key]))
                    control.press("Tab")
                page.locator(f'[data-label="{index}"]').fill(annotation["label"])
        elif kind == "audio.record":
            page.get_by_role("button", name="Prepare microphone", exact=True).click()
            page.get_by_role("button", name="Start recording", exact=True).click(timeout=30000)
            page.get_by_role("button", name="Record another take", exact=True).wait_for(timeout=30000)
        page.locator("#name").fill(spec["name"])
        # Reload exercises IndexedDB restoration before every contribution.
        page.get_by_text("Draft saved on this device. Ready to send.", exact=True).wait_for(timeout=15000)
        page.reload(wait_until="networkidle")
        lost_response = []
        if spec.get("retry_after_commit"):

            def lose_once(route):
                response = route.fetch()
                if not lost_response and response.ok:
                    lost_response.append(True)
                    route.abort("connectionreset")
                else:
                    route.fulfill(response=response)

            page.route("**/submissions", lose_once)
        if spec.get("offline_submit"):
            context.set_offline(True)
        send_label = {"audio.record": "Send recording", "subtitle.cues": "Send translation"}.get(
            kind, "Send contribution"
        )
        page.get_by_role("button", name=send_label, exact=True).click()
        if spec.get("offline_submit"):
            page.get_by_text("Queued on this device. Waiting for the owner’s receipt.", exact=True).wait_for()
            context.set_offline(False)
        try:
            page.get_by_role("button", name="New contribution", exact=True).wait_for(timeout=90000)
        except Exception as exc:
            raise RuntimeError("Contribution did not finish: " + page.locator("main").inner_text()) from exc
        if errors:
            raise RuntimeError("Browser errors: " + "; ".join(errors))
        screenshot = page.screenshot(full_page=True)
        # The controller retains screenshots; contributors never mount the owner's files.
        print(
            json.dumps(
                {
                    "actor": "Chromium browser",
                    "screenshot": base64.b64encode(screenshot).decode(),
                    "url_path": "invitation",
                    "restored": True,
                    "offline_queue": bool(spec.get("offline_submit")),
                    "lost_submission_response": bool(lost_response),
                    "transport": transport,
                }
            )
        )
        browser.close()


if __name__ == "__main__":
    result = main(json.load(sys.stdin))
    if result is not None:
        print(json.dumps(result))
