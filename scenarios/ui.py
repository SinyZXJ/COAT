"""Rendered owner/guest checks in the isolated host, including incomplete drafts."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import uuid
import time

import httpx
from playwright.sync_api import sync_playwright


def main():
    for _ in range(100):
        try:
            httpx.get("http://127.0.0.1:8765/api/health", trust_env=False).raise_for_status()
            break
        except httpx.TransportError:
            time.sleep(0.1)
    else:
        raise RuntimeError("Owner did not become ready for browser checks.")
    folder = Path("/work/probes")
    folder.mkdir(exist_ok=True)
    with closing(sqlite3.connect("/work/state/kernel.sqlite3")) as db:
        token = db.execute("SELECT value FROM settings WHERE key='owner_token'").fetchone()[0]
    with httpx.Client(
        base_url="http://127.0.0.1:8765/api/v2/owner/",
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
    ) as owner:

        def call(route, value):
            response = owner.post(route, json=value)
            response.raise_for_status()
            return response.json()

        source = folder / "partial.json"
        source.write_text('{"count":3,"private":"unchanged"}')
        numeric = call(
            "sources/tasks",
            {"path": str(source), "scope": {"pointers": ["/count"]}, "title": "A number in progress"},
        )
        image_source = folder / ("review-" + uuid.uuid4().hex + ".png")
        image_source.write_bytes(Path("/work/cases/normal-1-09/design.png").read_bytes())
        image = call(
            "sources/tasks",
            {"path": str(image_source), "scope": {}, "title": "A shared design"},
        )
        errors = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=["--no-sandbox"])
            context = browser.new_context(viewport={"width": 1100, "height": 850})
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))

            def guest(task):
                page.goto(
                    "http://127.0.0.1:8766/c/" + task["guest_url"].rsplit("/", 1)[-1],
                    wait_until="networkidle",
                )

            guest(numeric)
            page.locator("#f0").fill("")
            page.get_by_text("Draft saved on this device.", exact=True).wait_for()
            page.reload(wait_until="networkidle")
            assert page.locator("#f0").input_value() == ""
            page.locator("#f0").fill("42")
            page.locator("#name").fill("Maya")
            page.get_by_text("Draft saved on this device. Ready to send.", exact=True).wait_for()
            page.get_by_role("button", name="Send contribution", exact=True).click()
            page.get_by_role("button", name="New contribution", exact=True).wait_for()
            guest(image)
            page.get_by_role("button", name="Add region", exact=True).click()
            page.get_by_text("Draft saved on this device.", exact=True).wait_for()
            page.reload(wait_until="networkidle")
            assert page.locator("[data-label]").count() == 1
            assert page.locator("[data-label]").input_value() == ""
            page.locator("[data-label]").fill("Keep this spacing")
            page.locator("#name").fill("Maya")
            page.get_by_text("Draft saved on this device. Ready to send.", exact=True).wait_for()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(folder / "guest-mobile.png"), full_page=True)
            page.get_by_role("button", name="Send contribution", exact=True).click()
            page.get_by_role("button", name="New contribution", exact=True).wait_for()
            page.set_viewport_size({"width": 1100, "height": 850})
            page.goto("http://127.0.0.1:8765/#owner=" + token, wait_until="networkidle")
            task_button = page.locator('[data-task="' + image["id"] + '"]')
            task_button.click()
            page.locator("#detail img").first.wait_for()
            page.wait_for_function("() => document.querySelector('#detail img').naturalWidth > 0")
            page.screenshot(path=str(folder / "owner-review.png"), full_page=True)
            page.get_by_role("checkbox", name="Maya", exact=True).check()
            page.get_by_role("button", name="Preview selected", exact=True).click()
            page.get_by_role("button", name="Accept and return", exact=True).click()
            page.get_by_role("heading", name="Returned to your work", exact=True).wait_for()
            assert task_button.inner_text().replace("\n", " ") == "A shared design Image"
            page.screenshot(path=str(folder / "owner-returned.png"), full_page=True)
            assert not errors, errors
            text_source = folder / ("passage-" + uuid.uuid4().hex + ".md")
            text_source.write_bytes("PRIVATE\r\nA🌱B\r\nEND".encode())
            page.goto("http://127.0.0.1:8765/#source=" + str(text_source), wait_until="networkidle")
            page.reload(wait_until="networkidle")
            selection = page.get_by_role("textbox", name="Select the passage to share", exact=True)
            selection.evaluate(
                "e => {e.focus(); e.setSelectionRange(8, 12); e.dispatchEvent(new Event('select'));}"
            )
            page.get_by_label("Invitation title", exact=True).fill("Exact CRLF selection")
            page.get_by_role("button", name="Create invitation", exact=True).click()
            page.get_by_role("heading", name="Exact CRLF selection", exact=True).wait_for()
            selected = owner.get("tasks").json()["tasks"][0]
            assert selected["context"]["text"] == "A🌱B"
            assert not errors, errors
            browser.close()
    report = {
        "numeric_partial_draft": "restored",
        "annotation_partial_draft": "restored",
        "mobile_horizontal_overflow": False,
        "owner_visual_review": "passed",
        "accepted_sidebar_count": "updated",
        "browser_errors": errors,
        "crlf_emoji_selection": "exact",
    }
    (folder / "ui-report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
