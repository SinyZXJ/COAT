"""Exercise the recording and subtitle quick starts in fresh browsers on a loopback host."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import xml.etree.ElementTree as ET

from playwright.sync_api import expect, sync_playwright

from coat.audio import make_demo_wav
from coat.connections import Connections
from coat.server import make_server
from scenarios.actor import make_audio


def start_server(stack, server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stack.callback(server.server_close)
    stack.callback(thread.join, 10)
    stack.callback(server.shutdown)
    return f"http://127.0.0.1:{server.server_address[1]}"


def run(channel=None, screenshots=None):
    def capture(page, name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        if screenshots:
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshots / (name + ".png"), full_page=True)

    with TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp) / "Song"
        root.mkdir()
        source = root / "Song.sesx"
        shutil.copyfile(Path(__file__).parent / "fixtures/session.sesx", source)
        original = source.read_bytes()
        subtitles = root / "first-invitation.srt"
        shutil.copyfile(Path(__file__).resolve().parents[1] / "examples" / subtitles.name, subtitles)
        original_subtitles = subtitles.read_bytes()
        (root / "Guide.wav").write_bytes(make_demo_wav())
        data = Path(temp) / "state"
        guest = make_server("127.0.0.1", 0, data, root=root, role="guest")
        origin = start_server(stack, guest)
        connection = Connections(guest.server_address[1], local_url=origin)
        owner = make_server(
            "127.0.0.1", 0, data, root=root, role="owner", store=guest.store, connections=connection
        )
        owner_url = start_server(stack, owner)
        pw = stack.enter_context(sync_playwright())
        microphone = Path(temp) / "microphone.wav"
        make_audio(microphone, 440)
        browser = pw.chromium.launch(
            channel=channel,
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={microphone}",
            ],
        )
        stack.callback(browser.close)
        host = browser.new_context(permissions=["clipboard-read", "clipboard-write"]).new_page()
        guest_context = browser.new_context(
            permissions=["microphone"], viewport={"width": 390, "height": 844}
        )
        page = guest_context.new_page()
        errors = []
        for tab in (host, page):
            tab.on("pageerror", lambda exc: errors.append(str(exc)))
        host.goto(owner_url + "/#owner=" + guest.store.owner_token)
        host.get_by_role("button", name="Record a take").click()
        host.get_by_role("button", name="Song.sesx").click()
        host.locator("[data-guide]").click()
        host.get_by_role("button", name="Guide.wav").click()
        host.locator("#start").fill("2")
        host.get_by_role("button", name="Create invitation").click()
        host.get_by_role("button", name="Connect to share").click()
        host.locator("#mode").select_option("lan")
        capture(host, "share")
        host.get_by_role("button", name="Connect", exact=True).click()
        host.get_by_role("button", name="Copy invitation link").click()
        expect(host.get_by_role("button", name="Copied", exact=True)).to_be_visible()
        invitation = host.evaluate("navigator.clipboard.readText()")
        assert invitation.startswith(origin + "/c/")
        page.goto(invitation)
        page.bring_to_front()
        page.get_by_role("button", name="Prepare microphone").click()
        start_recording = page.get_by_role("button", name="Start recording", exact=True)
        try:
            expect(start_recording).to_be_visible(timeout=30000)
        except AssertionError as exc:
            status = page.locator("#record-status").inner_text()
            messages = page.locator("[data-error]:visible").all_text_contents()
            raise AssertionError(f"Microphone preparation failed: {status}, {messages}, {errors}") from exc
        start_recording.click()
        saved = "Draft saved on this device. Add your name to send."
        expect(page.locator("#save-state")).to_have_text(saved, timeout=30000)
        capture(page, "take-mobile")
        page.reload()
        expect(page.locator("#take-area audio")).to_be_visible()
        page.get_by_role("button", name="Send recording").click()
        expect(page.locator("#name")).to_be_focused()
        expect(page.locator("#name-error")).to_be_visible()
        assert guest.store.list_tasks()[0]["submission_count"] == 0
        capture(page, "missing-name")
        page.locator("#name").fill("Sam")
        expect(page.locator("#name-error")).to_be_empty()
        expect(page.locator("#save-state")).to_have_text("Draft saved on this device. Ready to send.")
        page.set_viewport_size({"width": 1100, "height": 850})
        capture(page, "take-desktop")
        lost = []

        def lose_receipt(route):
            result = route.fetch()
            assert result.ok
            if not lost:
                lost.append(True)
                route.abort("connectionreset")
            else:
                route.fulfill(response=result)

        page.route("**/submissions", lose_receipt)
        guest_context.set_offline(True)
        page.get_by_role("button", name="Send recording").click()
        queued = "Queued on this device. Waiting for the owner’s receipt."
        expect(page.locator("#save-state")).to_have_text(queued)
        assert not lost and guest.store.list_tasks()[0]["submission_count"] == 0
        with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/submissions")):
            guest_context.set_offline(False)
        expect(page.locator("#save-state")).to_have_text(queued)
        assert lost and guest.store.list_tasks()[0]["submission_count"] == 1
        capture(page, "queued")
        page.reload()
        expect(page.locator("#save-state")).to_have_text("Received by the owner. Awaiting review.")
        assert lost and guest.store.list_tasks()[0]["submission_count"] == 1
        host.get_by_role("checkbox", name="Sam", exact=True).check()
        host.get_by_role("button", name="Preview selected").click()
        host.get_by_role("button", name="Accept and return").click()
        expect(host.get_by_role("button", name="Open session copy")).to_be_visible()
        output = next(root.glob("*.COAT-*.sesx"))
        clip = ET.parse(output).findall(".//audioClip")[-1]
        assert int(clip.get("startPoint")) == 96000
        assert source.read_bytes() == original
        expect(page.locator("#save-state")).to_have_text("Returned to the project", timeout=12000)
        capture(host, "returned")
        capture(page, "receipt")
        host.set_viewport_size({"width": 390, "height": 844})
        capture(host, "returned-mobile")
        host.set_viewport_size({"width": 1100, "height": 850})
        page.get_by_role("button", name="New contribution").click()
        expect(page.get_by_role("button", name="Prepare microphone")).to_be_visible()
        expect(page.get_by_role("button", name="Send recording")).to_be_disabled()

        host.get_by_role("button", name="New invitation").click()
        host.get_by_role("button", name="Translate subtitles").click()
        host.get_by_role("button", name=subtitles.name).click()
        host.get_by_role("checkbox").first.check()
        host.get_by_role("button", name="Create invitation").click()
        host.get_by_role("button", name="Copy invitation link").click()
        expect(host.get_by_role("button", name="Copied", exact=True)).to_be_visible()
        page.goto(host.evaluate("navigator.clipboard.readText()"))
        page.set_viewport_size({"width": 390, "height": 844})
        translation = page.get_by_role("textbox", name="Your translation")
        send_translation = page.get_by_role("button", name="Send translation")
        expect(page.get_by_text("The train leaves at noon.", exact=True)).to_be_visible()
        expect(translation).to_have_value("")
        expect(send_translation).to_be_disabled()
        page.locator("#name").fill("Alex")
        page.locator(".optional-note summary").click()
        page.locator("#note").fill("Only a note")
        expect(send_translation).to_be_disabled()
        expect(page.locator("#save-state")).to_have_text("Draft saved on this device.")
        await_old = """async () => {
            const {readDraft, saveDraft} = await import('/storage.js');
            const token = location.pathname.split('/').pop();
            const draft = await readDraft(token);
            draft.editorState = [{value: 'The train leaves at noon.'}];
            draft.payload = {result: {values: {'1': 'The train leaves at noon.'}}, assets: {}};
            await saveDraft(token, draft);
        }"""
        page.evaluate(await_old)
        page.reload()
        expect(translation).to_have_value("")
        expect(send_translation).to_be_disabled()
        page.locator(".optional-note summary").click()
        capture(page, "subtitle-mobile")
        translation.fill("Le train part à midi.")
        expect(page.locator("#save-state")).to_have_text("Draft saved on this device. Ready to send.")
        page.reload()
        expect(translation).to_have_value("Le train part à midi.")
        page.set_viewport_size({"width": 1100, "height": 850})
        capture(page, "subtitle-desktop")
        send_translation.click()
        expect(page.locator("#save-state")).to_have_text("Received by the owner. Awaiting review.")
        host.get_by_role("checkbox", name="Alex", exact=True).check()
        host.get_by_role("button", name="Preview selected").click()
        host.get_by_role("button", name="Accept and return").click()
        expect(host.get_by_role("button", name="Open result")).to_be_visible()
        returned = next(root.glob("*.COAT-*.srt")).read_bytes()
        assert subtitles.read_bytes() == original_subtitles
        assert returned == original_subtitles.replace(
            b"The train leaves at noon.", "Le train part à midi.".encode()
        )
        assert not errors, errors
        print("Local first-use flow passed with two browser profiles and a synthetic microphone.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", help="Installed browser channel, such as chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    run(args.channel, args.screenshots)
