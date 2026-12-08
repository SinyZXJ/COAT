"""Run inside Scribus with --no-splash --no-gui --python-script and COAT_IDML_PROBE set."""

import json
import os
from pathlib import Path
import traceback

import scribus

folder = Path(os.environ["COAT_IDML_PROBE"])
try:
    (path,) = folder.glob("*.idml")
    scribus.openDoc(str(path))
    pages = scribus.pageCount()
    assert pages > 0
    layout = folder / "idml-import.sla"
    scribus.saveDocAs(str(layout))
    assert "Open at ten" in layout.read_text(encoding="utf-8")
    record = {
        "application": "Scribus",
        "version": scribus.scribus_version,
        "file": path.name,
        "pages": pages,
        "revised_text": "Open at ten",
    }
    scribus.closeDoc()
except Exception:
    record = {"error": traceback.format_exc()}
(folder / "scribus.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
