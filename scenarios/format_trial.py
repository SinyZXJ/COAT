"""Exercise the 20-format research matrix through local owner and guest HTTP listeners."""

import argparse
import base64
from collections import Counter
from contextlib import ExitStack
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread
from uuid import uuid4
import wave
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import httpx
from docx import Document
from lxml import html
import markdown
from openpyxl import load_workbook
from PIL import Image
import polib
from pptx import Presentation
from pypdf import PdfReader

from coat.server import make_server
from .format_fixtures import create, OLD, NEW, PRIVATE


def start(stack, server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stack.callback(server.server_close)
    stack.callback(thread.join, 10)
    stack.callback(server.shutdown)
    return f"http://127.0.0.1:{server.server_address[1]}"


def ok(response):
    response.raise_for_status()
    return response.json()


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


class Trial:
    def __init__(self, root, owner, guest):
        self.root, self.owner, self.guest = root, owner, guest
        self.rows = []

    def inspect(self, path):
        return self.owner.post("sources/inspect", json={"path": str(path)})

    def submit(self, name, scope, result, *, guest_name="Guest", assets=None, **settings):
        path = self.root / name
        ok(self.inspect(path))
        task = ok(
            self.owner.post(
                "sources/tasks",
                json={"path": str(path), "scope": scope, "title": "Review the selected item", **settings},
            )
        )
        guest_path = task["guest_url"].rsplit("/", 1)[-1]
        shared = ok(self.guest.get(guest_path))
        assert "source_binding" not in shared and str(path) not in json.dumps(shared)
        assert PRIVATE not in json.dumps(shared["context"])
        if "pointers" in scope:
            assert [f["path"] for f in shared["context"]["fields"]] == scope["pointers"]
        request = {
            "submission_key": str(uuid4()),
            "contributor": guest_name,
            "result": result,
            "assets": assets or {},
        }
        receipt = ok(self.guest.post(guest_path + "/submissions", json=request))
        assert ok(self.guest.post(guest_path + "/submissions", json=request))["id"] == receipt["id"]
        return {"task_id": task["id"], "submission_id": receipt["id"]}

    def deliver(self, *selections):
        preview = ok(self.owner.post("compositions", json={"selections": list(selections)}))
        assert all(not Path(item["path"]).exists() for item in preview["outputs"])
        route = "operations/" + preview["id"] + "/accept"
        delivered = ok(self.owner.post(route, json={}))
        assert delivered["status"] == "applied"
        assert ok(self.owner.post(route, json={}))["outputs"] == delivered["outputs"]
        return [Path(item["path"]) for item in delivered["outputs"]]

    def mark(self, fmt, route, evidence, outputs=()):
        self.rows.append(
            {
                "format": fmt,
                "route": route,
                "checked": evidence,
                "outputs": [str(p.relative_to(self.root)) for p in outputs],
            }
        )

    def passage(self, name, old, new):
        original = (self.root / name).read_bytes()
        text = original.decode("utf-8")
        assert text.count(old) == 1
        begin = text.index(old)
        selection = self.submit(name, {"start": begin, "end": begin + len(old)}, {"replacement": new})
        (path,) = self.deliver(selection)
        assert path.read_bytes() == original.replace(old.encode(), new.encode(), 1)
        return path

    def tables(self):
        name = "stock.xlsx"
        a, b = "/Stock/C2", "/Stock/C3"

        # An owner selects two independent scopes, then receives one workbook.
        def cell(key, value, user):
            sku = "A-01" if key == a else "B-22"
            return self.submit(
                name,
                {"pointers": [key]},
                {"values": {key: value}},
                guest_name=user,
                instructions=f"Confirm the physical count of SKU {sku} in your depot.",
            )

        first = cell(a, 8, "South")
        second = cell(b, 12, "North")
        (workbook_path,) = self.deliver(first, second)
        wb = load_workbook(workbook_path)
        assert (wb["Stock"]["C2"].value, wb["Stock"]["C3"].value) == (8, 12)
        assert wb["Stock"]["C2"].font.bold and wb["Stock"]["E2"].value == "=C2*D2"
        assert wb["Stock"]["B3"].value == PRIVATE and wb["Notes"]["A1"].value == "Owner only"
        with ZipFile(self.root / name) as before, ZipFile(workbook_path) as after:
            assert set(before.namelist()) == set(after.namelist())
            for member in set(before.namelist()) - {"xl/worksheets/sheet1.xml", "xl/workbook.xml"}:
                assert before.read(member) == after.read(member)
        rejected = self.owner.post(
            "sources/tasks", json={"path": str(self.root / name), "scope": {"pointers": ["/Stock/E2"]}}
        )
        assert rejected.status_code == 400 and rejected.json()["code"] == "invalid_scope"
        late = cell(a, 10, "South")
        edited_source = self.root / name
        original = edited_source.read_bytes()
        try:
            owner_revision = load_workbook(edited_source)
            owner_revision["Stock"]["C2"] = 11
            owner_revision.save(edited_source)
            response = self.owner.post("compositions", json={"selections": [late]})
            assert response.status_code == 409 and response.json()["code"] == "source_conflict"
            assert load_workbook(edited_source)["Stock"]["C2"].value == 11
        finally:
            edited_source.write_bytes(original)
        self.mark(
            "XLSX",
            "scoped",
            "Two separate guests, one workbook, formula/style/second sheet, stale revision rejected",
            [workbook_path],
        )
        (path,) = self.deliver(self.submit("stock.csv", {"cells": [[0, 2]]}, {"values": {"0:2": "8"}}))
        assert read_csv(path)[1:] == [["A-01", "South", "8"], ["B-22", PRIVATE, "9"]]
        self.mark("CSV", "scoped", "One inventory count updated; another department preserved", [path])

    def text_formats(self):
        cases = (
            ("TXT", "sign.txt", OLD, NEW),
            ("Markdown", "home.md", OLD, NEW),
            ("HTML", "visit.html", OLD, NEW),
            ("PO", "messages.po", "Hello {name}", "Greetings {name}"),
            ("XLIFF", "messages.xlf", "Salut", "Bonjour"),
            ("TeX", "report.tex", OLD, NEW),
            ("GeoJSON", "trees.geojson", "Needs inspection", "Pruned"),
        )
        for fmt, name, old, new in cases:
            path = self.passage(name, old, new)
            value = path.read_text(encoding="utf-8")
            evidence = "Only selected text changed; original CRLF bytes retained"
            if fmt == "Markdown":
                rendered = html.fromstring(markdown.markdown(value.split("---\n", 2)[-1]))
                assert new in rendered.text_content() and rendered.xpath("//a/@href") == ["visit.html"]
                evidence = "Markdown rendered with new hours and original link"
            elif fmt == "HTML":
                page = html.fromstring(value)
                assert page.get_element_by_id("hours").text == new
                assert all((self.root / ref).is_file() for ref in page.xpath("//img/@src"))
                evidence = "Parsed HTML content node and both local image references"
            elif fmt == "PO":
                catalog = polib.pofile(str(path))
                assert (
                    catalog.find("Welcome {name}").msgstr == new
                    and len(catalog.find("file").msgstr_plural) == 2
                )
                assert catalog.to_binary()
                evidence = "PO parsed and compiled to MO; placeholder and plural entry preserved"
            elif fmt == "XLIFF":
                target = ET.parse(path).find(".//{*}target")
                assert target.text.strip() == new and target[0].get("id") == "1"
                evidence = "XLIFF 1.2 target parsed with original inline placeholder"
            elif fmt == "TeX":
                assert r"\ref{hours}" in value and r"\label{hours}" in value
                evidence = "LaTeX paragraph returned; reference and label preserved"
            elif fmt == "GeoJSON":
                old_features = json.loads((self.root / name).read_bytes())["features"]
                features = json.loads(value)["features"]
                assert features[0]["properties"]["condition"] == new and features[1] == old_features[1]
                assert (features[0]["id"], features[0]["geometry"]) == (
                    old_features[0]["id"],
                    old_features[0]["geometry"],
                )
                evidence = "Feature ID, geometry and second point preserved"
            self.mark(fmt, "scoped" if fmt == "TXT" else "text-selection", evidence, [path])
        (path,) = self.deliver(
            self.submit("hours.json", {"pointers": ["/store/hours"]}, {"values": {"/store/hours": NEW}})
        )
        assert json.loads(path.read_bytes()) == {"store": {"hours": NEW}, "private": PRIVATE}
        self.mark("JSON", "scoped", "Store hours returned; private sibling preserved", [path])

    def media(self):
        for fmt, name in (("JPEG", "facade.jpg"), ("PNG", "badge.png")):
            box = {"x": 60, "y": 42, "width": 120, "height": 36, "label": "Use the west entrance"}
            (path,) = self.deliver(self.submit(name, {}, {"annotations": [box]}))
            annotated = json.loads(path.read_bytes())
            assert (
                annotated["annotations"] == [box]
                and annotated["image_sha256"] == sha256((self.root / name).read_bytes()).hexdigest()
            )
            with Image.open(self.root / ("new-" + name)) as replacement:
                assert replacement.size == (300, 160) and replacement.format == fmt
                if fmt == "PNG":
                    assert replacement.getpixel((0, 0))[3] == 0
            output = self.replacement(name, "new-" + name, "image/" + fmt.lower(), workflow="image.replace")
            with Image.open(output) as returned:
                returned.load()
                assert returned.size == (300, 160) and returned.format == fmt
                if fmt == "PNG":
                    assert returned.getpixel((0, 0))[3] == 0
            self.mark(
                fmt,
                "image replacement",
                "Original annotation sidecar and byte-exact replacement verified",
                [output, path],
            )
        for fmt, name in (("SRT", "talk.srt"), ("WebVTT", "talk.vtt")):
            (path,) = self.deliver(self.submit(name, {"cue_ids": ["1"]}, {"values": {"1": NEW}}))
            assert path.read_bytes() == (self.root / name).read_bytes().replace(OLD.encode(), NEW.encode())
            self.mark(fmt, "scoped", "First subtitle edited; timing, header and other cue retained", [path])
        take = (self.root / "take.wav").read_bytes()
        assets = {"take.wav": {"media_type": "audio/wav", "data_base64": base64.b64encode(take).decode()}}
        selection = self.submit(
            "podcast.sesx",
            {"start_seconds": 2},
            {"take": "take.wav"},
            assets=assets,
            guide_path=str(self.root / "Imported Files" / "guide.wav"),
            config={"bpm": 120, "bars": 4, "beats_per_bar": 4},
        )
        outputs = self.deliver(selection)
        session = next(p for p in outputs if p.suffix == ".sesx")
        media = next(p for p in outputs if p.suffix == ".wav")
        assert media.read_bytes() == take
        with wave.open(str(media)) as pcm:
            assert (pcm.getnchannels(), pcm.getframerate(), pcm.getnframes()) == (1, 48000, 384000)
        tree = ET.parse(session)
        clips = list(tree.iter("audioClip"))
        assert len(clips) == 2 and any(c.get("startPoint") == "96000" for c in clips)
        assert any(
            (session.parent / f.get("relativePath")).resolve() == media.resolve() for f in tree.iter("file")
        )
        self.mark("SESX", "scoped", "Second clip at sample 96000 linked to returned take", [session])
        self.mark("WAV", "audio-delivery", "Dry PCM identical to submitted 8-second synthetic take", [media])

    def replacement(self, name, revised, media, **settings):
        data = (self.root / revised).read_bytes()
        upload = {"revision": {"media_type": media, "data_base64": base64.b64encode(data).decode()}}
        selection = self.submit(name, {}, {"file": "revision"}, assets=upload, **settings)
        (output,) = self.deliver(selection)
        assert output.read_bytes() == data and output.suffix == Path(name).suffix
        return output

    def binary_formats(self):
        from coat.adapters.replacements import MEDIA

        for fmt in ("PPTX", "PDF"):
            suffix = "." + fmt.lower()
            name = "session-A" + suffix
            output = self.replacement(name, "new-" + name, MEDIA[suffix])
            if fmt == "PPTX":
                assert [s.shapes.title.text for s in Presentation(output).slides] == ["Session A", NEW]
            else:
                assert [p.extract_text().strip() for p in PdfReader(output).pages] == ["Session A", NEW]
            outputs = [output]
            if fmt == "PDF":
                proof = self.replacement(name, "proof-with-note.pdf", MEDIA[suffix])
                assert (
                    PdfReader(proof).pages[1].annotations[0].get_object()["/Contents"]
                    == "Please change nine to ten."
                )
                outputs.append(proof)
            self.mark(
                fmt,
                "whole-file revision",
                "Byte-exact delivery; two pages/slides and revised second title verified",
                outputs,
            )
        for fmt, name, expected in (("DOCX", "review.docx", OLD), ("IDML", "magazine.idml", "Lorem ipsum")):
            path = self.root / name
            fields = ok(self.inspect(path))["fields"]
            key = next(f["path"] for f in fields if f["value"].startswith(expected))
            (output,) = self.deliver(self.submit(name, {"pointers": [key]}, {"values": {key: NEW}}))
            with ZipFile(path) as original, ZipFile(output) as changed:
                assert changed.testzip() is None and original.namelist() == changed.namelist()
                members = [n for n in original.namelist() if original.read(n) != changed.read(n)]
                assert len(members) == 1
                tree = ET.fromstring(changed.read(members[0]))
                if fmt == "DOCX":
                    assert members == ["word/document.xml"]
                    assert [n.text for n in tree.findall(".//{*}ins/{*}r/{*}t")] == [NEW]
                    assert [n.text for n in tree.findall(".//{*}del/{*}r/{*}delText")] == [OLD]
                    assert Document(output).paragraphs[-1].text == "Unchanged appendix."
                else:
                    assert (
                        members[0].startswith("Stories/")
                        and changed.infolist()[0].filename == original.infolist()[0].filename
                    )
                    old = ET.fromstring(original.read(members[0]))
                    nodes = [n for n in old.iter("Content") if (n.text or "").startswith(expected)]
                    nodes[0].text = NEW
                    assert ET.tostring(old) == ET.tostring(tree)
            self.mark(
                fmt,
                "scoped text",
                "Selected text returned; untouched package members verified; Word tracks edits"
                if fmt == "DOCX"
                else "One story text changed; layout and other package members verified",
                [output],
            )

    def handoffs(self):
        supplier = list(load_workbook(self.root / "supplier.xlsx").active.values)[1:]
        all_skus = Counter(row[0] for row in supplier)
        catalog = read_csv(self.root / "catalog.csv")
        missing = set(all_skus) - {row[4] for row in catalog[1:]}
        assert missing == {"UNKNOWN"} and all_skus["B-22"] == 2
        # The runner matches SKUs; COAT only handles the price approval in the existing CSV.
        price = next(price for sku, price in supplier if sku == "A-01")
        normal = self.submit(
            "catalog.csv",
            {"cells": [[0, 5]]},
            {"values": {"0:5": str(price)}},
            instructions="Approve the 4.75 price for A-01.",
        )
        exception = self.submit(
            "catalog.csv",
            {"cells": [[1, 5]]},
            {"values": {"1:5": "7.00"}},
            guest_name="Supplier",
            instructions="B-22 has quotes of 5 and 7. Confirm the final price.",
        )
        (path,) = self.deliver(normal, exception)
        catalog[1][5], catalog[2][5] = "4.75", "7.00"
        assert read_csv(path) == catalog
        (answers,) = self.deliver(
            self.submit(
                "questions.csv",
                {"cells": [[0, 3]]},
                {"values": {"0:3": "Packing supplies"}},
                instructions="What was the 19.95 purchase on transaction T-01 for?",
            )
        )
        assert read_csv(answers)[1][-1] == "Packing supplies" and read_csv(answers)[2][-1] == "Pending"
        (selects,) = self.deliver(
            self.submit(
                "selects.csv",
                {"cells": [[1, 2]]},
                {"values": {"1:2": "yes"}},
                instructions="Confirm shoot-b:12, IMG_0012.jpg, for the final edit.",
            )
        )
        assert read_csv(selects)[1:] == [
            ["shoot-a:12", "IMG_0012.jpg", "no"],
            ["shoot-b:12", "IMG_0012.jpg", "yes"],
        ]
        (chosen,) = [
            self.root / asset.split(":")[0] / name
            for asset, name, selected in read_csv(selects)[1:]
            if selected == "yes"
        ]
        assert chosen.read_bytes() == (self.root / "new-facade.jpg").read_bytes()
        return {
            name: str(p.relative_to(self.root))
            for name, p in (
                ("supplier-price-review", path),
                ("transaction-question", answers),
                ("photo-selection", selects),
            )
        }


def workbook_browser(root, owner_url, token, channel):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel)
        try:
            host = browser.new_context(permissions=["clipboard-read", "clipboard-write"]).new_page()
            guest = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
            host.goto(owner_url + "/#owner=" + token)
            host.get_by_role("button", name="Review table cells").click()
            host.get_by_role("button", name="stock.xlsx").click()
            host.get_by_role("checkbox", name="/Stock/C2").check()
            host.locator("#instructions").fill("Confirm the physical count for SKU A-01.")
            host.get_by_role("button", name="Create invitation").click()
            host.get_by_role("button", name="Copy invitation link").click()
            expect(host.get_by_role("button", name="Copied", exact=True)).to_be_visible()
            guest.goto(host.evaluate("navigator.clipboard.readText()"))
            expect(guest.get_by_text("Confirm the physical count for SKU A-01.")).to_be_visible()
            expect(guest.get_by_text(PRIVATE)).to_have_count(0)
            guest.locator("#f0").fill("15")
            guest.locator("#name").fill("Depot lead")
            assert guest.locator(".brand img").evaluate("(img) => img.complete && img.naturalWidth > 0")
            assert guest.evaluate("document.documentElement.scrollWidth <= innerWidth")
            guest.screenshot(path=root.parent / "workbook-mobile.png", full_page=True)
            guest.get_by_role("button", name="Send contribution").click()
            expect(guest.get_by_text("Received by the owner. Awaiting review.", exact=True)).to_be_visible()
            host.get_by_role("button", name="Refresh contributions").click()
            host.get_by_role("checkbox", name="Depot lead", exact=True).check()
            host.get_by_role("button", name="Preview selected").click()
            host.get_by_role("button", name="Accept and return").click()
            expect(host.get_by_role("button", name="Open result")).to_be_visible()
            (returned,) = root.glob("stock.COAT-*.xlsx")
            assert load_workbook(returned)["Stock"]["C2"].value == 15
            from .format_browser import file_workflows

            file_workflows(root, host, guest)
        finally:
            browser.close()


def run(destination, browser_channel=None):
    destination.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix="trial-", dir=destination)).resolve()
    root = folder / "project"
    root.mkdir()
    create(root)
    originals = {p: sha256(p.read_bytes()).digest() for p in root.rglob("*") if p.is_file()}
    with ExitStack() as stack:
        guest = make_server("127.0.0.1", 0, folder / "state", root=root, role="guest")
        public_url = start(stack, guest)
        owner = make_server(
            "127.0.0.1",
            0,
            folder / "state",
            public_url=public_url,
            root=root,
            role="owner",
            store=guest.store,
        )
        owner_url = start(stack, owner)
        local = stack.enter_context(
            httpx.Client(
                base_url=owner_url + "/api/v2/owner/",
                trust_env=False,
                headers={"Authorization": "Bearer " + guest.store.owner_token},
            )
        )
        public = stack.enter_context(httpx.Client(base_url=public_url + "/api/v2/guest/", trust_env=False))
        if browser_channel:
            workbook_browser(root, owner_url, guest.store.owner_token, browser_channel)
        trial = Trial(root, local, public)
        trial.tables()
        trial.text_formats()
        trial.media()
        trial.binary_formats()
        exchanges = trial.handoffs()
        assert len({row["format"] for row in trial.rows}) == len(trial.rows) == 20
        assert all(sha256(path.read_bytes()).digest() == digest for path, digest in originals.items())
        report = {
            "transport": "two local HTTP listeners; simulated contributors",
            "formats": trial.rows,
            "exchanges": exchanges,
            "browser": {
                "channel": browser_channel,
                "formats": ["XLSX", "PPTX", "PDF", "DOCX", "IDML", "JPEG", "PNG"] if browser_channel else [],
            },
        }
        (folder / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(folder)
    print(dict(Counter(row["route"] for row in trial.rows)))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("artifacts/format-trials"))
    parser.add_argument(
        "--browser", help="Also exercise seven file workflows through owner and guest browser pages."
    )
    args = parser.parse_args()
    run(args.output, args.browser)
