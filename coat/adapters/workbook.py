"""Scoped edits to existing scalar cells in ordinary, unsigned XLSX workbooks."""

import io
import math
import posixpath
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree

from coat.contracts import AdapterError, PreparedChange, PreparedTask, Write
from .compose import same_source, unique_changes
from .fields import FieldsAdapter, MAX_FIELDS
from .files import checked_snapshot, copy_path, read_source, require_no_assets, require_no_options, snapshot

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def xml(archive, name):
    root = etree.fromstring(
        archive.read(name), parser=etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    )
    if root.getroottree().docinfo.doctype:
        raise AdapterError("This workbook XML is unsupported.", "invalid_source")
    return root


def plain_string(node):
    text = node.find(MAIN + "t") if node is not None else None
    if text is None:
        return None
    return text.text or ""


class Workbook:
    def __init__(self, data):
        self.data = data
        self.fields = {}
        self.sheets = {}
        self.strings_member = None
        try:
            with ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if (
                    len(entries) > 2000
                    or len(set(archive.namelist())) != len(entries)
                    or sum(i.file_size for i in entries) > 32 * 1024 * 1024
                    or any(i.flag_bits & 1 for i in entries)
                ):
                    raise AdapterError("Use a smaller, unencrypted workbook.", "invalid_source")
                if any(
                    n.startswith("_xmlsignatures/") or n.endswith("vbaProject.bin")
                    for n in archive.namelist()
                ):
                    raise AdapterError("Choose an unsigned workbook without macros.", "invalid_source")
                self.document = xml(archive, "xl/workbook.xml")
                links = {}
                for link in xml(archive, "xl/_rels/workbook.xml.rels"):
                    if link.get("TargetMode") != "External":
                        target = link.get("Target", "")
                        links[link.get("Id")] = (
                            link.get("Type", "").rsplit("/", 1)[-1],
                            posixpath.normpath(posixpath.join("xl", target)).lstrip("/"),
                        )
                strings = []
                for kind, name in links.values():
                    if kind == "sharedStrings":
                        self.strings_member = name
                        strings = [plain_string(item) for item in xml(archive, name).findall(MAIN + "si")]
                for sheet in self.document.iter(MAIN + "sheet"):
                    kind, member = links[sheet.get(REL + "id")]
                    if sheet.get("state", "visible") == "visible" and kind == "worksheet":
                        self.read_sheet(xml(archive, member), member, sheet.get("name"), strings)
                if not self.fields:
                    raise AdapterError(
                        "No editable text or number cells were found in this workbook.", "invalid_source"
                    )
        except AdapterError:
            raise
        except (
            BadZipFile,
            KeyError,
            ValueError,
            IndexError,
            TypeError,
            etree.XMLSyntaxError,
            RuntimeError,
        ) as err:
            raise AdapterError("Cannot read this XLSX workbook.", "invalid_source") from err

    def read_sheet(self, root, member, name, strings):
        if root.find(MAIN + "sheetProtection") is not None or any(
            f.get("t") in {"array", "dataTable"} for f in root.iter(MAIN + "f")
        ):
            return
        self.sheets[member] = root
        for row in root.iter(MAIN + "row"):
            if row.get("hidden") in ("1", "true"):
                continue
            for cell in row.findall(MAIN + "c"):
                coord = cell.get("r", "")
                if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", coord) or cell.find(MAIN + "f") is not None:
                    continue
                kind = cell.get("t", "n")
                value = cell.findtext(MAIN + "v")
                if kind == "s" and value is not None and value.isdecimal():
                    value = strings[int(value)]
                elif kind == "inlineStr":
                    value = plain_string(cell.find(MAIN + "is"))
                elif kind == "n" and value is not None:
                    value = float(value)
                    if not math.isfinite(value):
                        continue
                else:
                    continue
                if value is not None:
                    key = "/" + name.replace("~", "~0").replace("/", "~1") + "/" + coord
                    self.fields[key] = (member, cell, value, f"{name} · {coord}")
                    if len(self.fields) > 10000:
                        raise AdapterError(
                            "Choose a workbook with at most 10,000 editable cells.", "source_too_large"
                        )

    def edit(self, values):
        changed = set()
        converted_shared_string = False
        for key, value in values.items():
            member, cell, original, _ = self.fields[key]
            if value == original:
                continue
            changed.add(member)
            if isinstance(original, str):
                if cell.get("t") == "s":
                    converted_shared_string = True
                for tag in ("v", "is"):
                    old = cell.find(MAIN + tag)
                    if old is not None:
                        cell.remove(old)
                cell.set("t", "inlineStr")
                node = etree.Element(MAIN + "is")
                cell.insert(0, node)
                text = etree.SubElement(node, MAIN + "t")
                text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                try:
                    text.text = value
                except ValueError as exc:
                    raise AdapterError(
                        "Cell text contains an unsupported XML character.", "invalid_result"
                    ) from exc
            else:
                cell.find(MAIN + "v").text = str(value)
        if not changed:
            return self.data
        updates = {name: etree.tostring(self.sheets[name], encoding="UTF-8") for name in changed}
        calc = self.document.find(MAIN + "calcPr")
        if calc is not None:
            calc.set("fullCalcOnLoad", "1")
            updates["xl/workbook.xml"] = etree.tostring(self.document, encoding="UTF-8")
        output = io.BytesIO()
        with ZipFile(io.BytesIO(self.data)) as source, ZipFile(output, "w") as target:
            if converted_shared_string:
                shared = xml(source, self.strings_member)
                # Unchanged cells can still reference the old entry. Excel permits
                # omitting these two optional counts when the table is retained.
                shared.attrib.pop("count", None)
                shared.attrib.pop("uniqueCount", None)
                updates[self.strings_member] = etree.tostring(shared, encoding="UTF-8")
            for item in source.infolist():
                target.writestr(
                    item, updates[item.filename] if item.filename in updates else source.read(item)
                )
        return output.getvalue()


class WorkbookAdapter(FieldsAdapter):
    kind = "xlsx.cells"

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if not isinstance(config, dict) or config or not binding:
            raise AdapterError("Select cells in a saved workbook.", "invalid_config")
        path, data = read_source(binding.get("path"))
        workbook = Workbook(data)
        pointers = binding.get("pointers")
        if (
            not isinstance(pointers, list)
            or not 1 <= len(pointers) <= MAX_FIELDS
            or any(not isinstance(p, str) or p not in workbook.fields for p in pointers)
            or len(set(pointers)) != len(pointers)
        ):
            raise AdapterError(f"Choose 1–{MAX_FIELDS} distinct editable workbook cells.", "invalid_scope")
        fields = []
        for key in pointers:
            _, _, value, label = workbook.fields[key]
            schema = {"type": "string", "maxLength": 32767} if isinstance(value, str) else {"type": "number"}
            fields.append({"path": key, "label": label, "value": value, "schema": schema})
        task = FieldsAdapter().prepare({"fields": fields}, {})
        return PreparedTask(
            task.context, task.result_schema, "json.fields", {}, snapshot(path, data, pointers=pointers)
        )

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        self.validate_result(context, result, assets)
        path, data, check = checked_snapshot(binding)
        values = result["values"]
        if set(values) != set(binding["pointers"]):
            raise AdapterError("Return only the invited workbook cells.", "scope_violation")
        workbook = Workbook(data)
        changes = [
            {"path": key, "before": workbook.fields[key][2], "after": value} for key, value in values.items()
        ]
        return PreparedChange(
            {"kind": self.kind, "changes": changes},
            [check],
            [Write(copy_path(path, operation_id), workbook.edit(values), MEDIA)],
        )

    def compose(self, selections, operation_id, export_dir):
        binding = same_source(selections)
        values = unique_changes([item.result["values"] for item in selections])
        fields = [field for item in selections for field in item.context["fields"]]
        return self.plan(
            {"fields": fields},
            dict(binding, pointers=list(values)),
            {"values": values},
            {},
            {},
            operation_id,
            export_dir,
        )
