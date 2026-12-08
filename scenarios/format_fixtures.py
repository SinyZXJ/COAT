"""Build an offline, fictional store, inventory, event and publication for format trials."""

import json
from pathlib import Path
import shutil
import wave
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.styles import Font
from PIL import Image, ImageDraw
from pptx import Presentation
from pypdf import PdfWriter
from pypdf.annotations import Text
from reportlab.pdfgen.canvas import Canvas

from coat.audio import make_demo_wav


FIXTURES = Path(__file__).with_name("fixtures")
OLD = "Open at nine"
NEW = "Open at ten"
PRIVATE = "North-depot-private"


def create(root):
    def write(name, text):
        (root / name).write_bytes(text.encode("utf-8"))

    write("home.md", f"---\nlocation: Arcade\n---\n# Workshop\n\n{OLD}.\n\n[Visit](visit.html)\n")
    write(
        "visit.html",
        f'<!doctype html><html lang="en"><title>Workshop</title><h1>Visit</h1>'
        f'<p id="hours">{OLD}</p><img src="facade.jpg" alt="Entrance"><img src="badge.png" alt="Badge"></html>',
    )
    write("sign.txt", f"Workshop\r\n{OLD}\r\nStation Road\r\n")
    write("hours.json", json.dumps({"store": {"hours": OLD}, "private": PRIVATE}, indent=2))
    write("stock.csv", f"SKU,Dept,Count\r\nA-01,South,6\r\nB-22,{PRIVATE},9\r\n")
    book = Workbook()
    inventory = book.active
    inventory.title = "Stock"
    for row in (
        ("SKU", "Dept", "Count", "Retail", "Total"),
        ("A-01", "South", 6, 4.5, "=C2*D2"),
        ("B-22", PRIVATE, 9, 6, "=C3*D3"),
    ):
        inventory.append(row)
    inventory["C2"].font = Font(bold=True)
    book.create_sheet("Notes")["A1"] = "Owner only"
    book.save(root / "stock.xlsx")
    supplier = Workbook()
    for row in (("SKU", "Price"), ("A-01", 4.75), ("B-22", 5), ("B-22", 7), ("UNKNOWN", 8)):
        supplier.active.append(row)
    supplier.save(root / "supplier.xlsx")
    write(
        "catalog.csv",
        "Handle,Title,Option1 Name,Option1 Value,Variant SKU,Variant Price\r\n"
        "cup,Cup,Size,Small,A-01,4.50\r\ncup,,Size,Large,B-22,6.00\r\n",
    )
    write(
        "questions.csv",
        f"ID,Amount,Question,Answer\nT-01,19.95,Purpose?,Pending\nT-02,52.10,{PRIVATE},Pending\n",
    )
    write("selects.csv", "Asset,Filename,Selected\nshoot-a:12,IMG_0012.jpg,no\nshoot-b:12,IMG_0012.jpg,no\n")
    for name, mode, bg in (("facade.jpg", "RGB", "#eadcc7"), ("badge.png", "RGBA", (0, 0, 0, 0))):
        im = Image.new(mode, (300, 160), bg)
        drawing = ImageDraw.Draw(im)
        drawing.rounded_rectangle((55, 38, 248, 124), radius=10, fill="#283c40")
        drawing.text((80, 72), "WORKSHOP", fill="white")
        im.save(root / name)
        drawing.text((80, 92), "WEST ENTRANCE", fill="white")
        im.save(root / ("new-" + name))
    for shoot, image in (("shoot-a", "facade.jpg"), ("shoot-b", "new-facade.jpg")):
        (root / shoot).mkdir()
        shutil.copyfile(root / image, root / shoot / "IMG_0012.jpg")
    for name, marks, header in (("talk.srt", ",", ""), ("talk.vtt", ".", "WEBVTT\n\n")):
        timings = (
            "1\n00:00:00,000 --> 00:00:02,000\n" + OLD + "\n\n2\n00:00:03,000 --> 00:00:05,000\nWelcome.\n"
        )
        write(name, header + timings.replace(",", marks))
    (root / "Imported Files").mkdir()
    guide = root / "Imported Files" / "guide.wav"
    guide.write_bytes(make_demo_wav())
    shutil.copyfile(FIXTURES / "session.sesx", root / "podcast.sesx")
    # Different, deterministic dry signal from the guide. No microphone required.
    with wave.open(str(root / "take.wav"), "wb") as handle:
        handle.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        handle.writeframes((b"\x00\x10" * 48 + b"\x00\xf0" * 48) * 4000)
    write(
        "messages.po",
        'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        '#: menu:1\nmsgid "Welcome {name}"\nmsgstr "Hello {name}"\n\n'
        'msgid "file"\nmsgid_plural "files"\nmsgstr[0] "file"\nmsgstr[1] "files"\n',
    )
    write(
        "messages.xlf",
        '<xliff xmlns="urn:oasis:names:tc:xliff:document:1.2" version="1.2">'
        '<file original="app" source-language="en" target-language="fr" datatype="plaintext"><body>'
        '<trans-unit id="welcome"><source>Hello <x id="1"/></source><target>Salut <x id="1"/></target>'
        "</trans-unit></body></file></xliff>",
    )
    write(
        "report.tex",
        r"\documentclass{article}"
        + "\n"
        + r"\begin{document}"
        + "\n"
        + r"\section{Hours}\label{hours}"
        + "\n"
        + OLD
        + ". See section "
        + r"\ref{hours}."
        + "\n"
        + r"\end{document}"
        + "\n",
    )
    write(
        "trees.geojson",
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "id": ref,
                        "properties": {"condition": condition},
                        "geometry": {"type": "Point", "coordinates": [x, 1.30]},
                    }
                    for ref, condition, x in (("T-1", "Needs inspection", 103.8), ("T-2", "Healthy", 103.9))
                ],
            },
            indent=2,
        ),
    )
    for version, copy in (("", OLD), ("new-", NEW)):
        deck = Presentation()
        for title in ("Session A", copy):
            deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = title
        deck.save(root / (version + "session-A.pptx"))
        pdf = Canvas(str(root / (version + "session-A.pdf")), invariant=1, pageCompression=1)
        for line in ("Session A", copy):
            pdf.drawString(72, 690, line)
            pdf.showPage()
        pdf.save()
    with PdfWriter(clone_from=root / "session-A.pdf") as proof:
        proof.add_annotation(1, Text(rect=(72, 680, 150, 710), text="Please change nine to ten."))
        proof.write(root / "proof-with-note.pdf")
    doc = Document()
    doc.add_heading("Operations report", 0)
    doc.add_paragraph(OLD)
    doc.add_paragraph("Unchanged appendix.")
    doc.save(root / "review.docx")
    paragraph = doc.paragraphs[1]
    paragraph.clear()
    for i, (tag, text_tag, value) in enumerate((("del", "delText", OLD), ("ins", "t", NEW)), start=1):
        change = OxmlElement("w:" + tag)
        change.set(qn("w:id"), str(i))
        change.set(qn("w:author"), "Fixture reviewer")
        run = OxmlElement("w:r")
        text = OxmlElement("w:" + text_tag)
        text.text = value
        run.append(text)
        change.append(run)
        paragraph._p.append(change)
    doc.save(root / "review-with-revisions.docx")
    shutil.copyfile(FIXTURES / "two-articles.idml", root / "magazine.idml")
    with ZipFile(root / "magazine.idml") as archive:
        assert archive.testzip() is None
        assert any(
            node.text
            for member in archive.namelist()
            if member.startswith("Stories/")
            for node in ET.fromstring(archive.read(member)).iter("Content")
        )
