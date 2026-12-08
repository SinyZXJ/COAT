"""Open the returned PDF on page two in the installed Chromium PDF viewer."""

import argparse
import json
from io import BytesIO
from pathlib import Path

from playwright.sync_api import sync_playwright
from PIL import Image


def verify(folder, channel):
    pdf = folder / "returned.pdf"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=False)
        try:
            page = browser.new_page(viewport={"width": 1120, "height": 840})
            page.goto(pdf.as_uri() + "#page=2&zoom=100")
            page.wait_for_load_state("load")
            # The browser's PDF viewer paints on a separate extension surface.
            for _ in range(30):
                page.wait_for_timeout(500)
                screenshot = page.screenshot()
                with Image.open(BytesIO(screenshot)) as image:
                    pixels = image.convert("L").histogram()
                    if sum(pixels[245:]) > 0.25 * image.width * image.height:
                        (folder / "pdf-viewer.png").write_bytes(screenshot)
                        break
            else:
                raise RuntimeError("No rendered paper visible in the PDF viewer.")
            evidence = {"file": pdf.name, "browser": channel, "version": browser.version, "requested_page": 2}
            (folder / "pdf-viewer.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    verify(args.folder.resolve(), args.channel)
