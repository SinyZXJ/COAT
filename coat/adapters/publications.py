"""Edit selected styled text in a Word or InDesign package."""

from copy import deepcopy
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from lxml import etree

from ..contracts import AdapterError, PreparedChange, PreparedTask, Write
from .compose import same_source, unique_changes
from .fields import FieldsAdapter, MAX_FIELDS
from .files import checked_snapshot, copy_path, read_source, require_no_assets, require_no_options, snapshot

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ID = "{http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MEDIA = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".idml": "application/vnd.adobe.indesign-idml-package",
}


def check_package(archive):
    entries = archive.infolist()
    if (
        len(entries) > 4000
        or len(set(archive.namelist())) != len(entries)
        or sum(i.file_size for i in entries) > 64 * 1024**2
        or any(i.flag_bits & 1 for i in entries)
    ):
        raise AdapterError("Choose a smaller, unencrypted package.", "invalid_source")
    if any(
        n.lower().startswith("_xmlsignatures/") or n.lower().endswith("vbaproject.bin")
        for n in archive.namelist()
    ):
        raise AdapterError("Choose an unsigned, macro-free document.", "invalid_source")


def read_xml(archive, name):
    root = etree.fromstring(archive.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise AdapterError("Unsupported document XML.", "invalid_source")
    return root


class Publication:
    def __init__(self, suffix, data):
        self.data = data
        self.fields = {}
        self.parts = {}
        self.word = suffix == ".docx"
        try:
            with ZipFile(BytesIO(data)) as archive:
                check_package(archive)
                if self.word:
                    self.read_word(archive)
                else:
                    self.read_stories(archive)
        except (
            BadZipFile,
            KeyError,
            etree.XMLSyntaxError,
            OSError,
            RuntimeError,
            NotImplementedError,
        ) as exc:
            raise AdapterError("The document package could not be read.", "invalid_source") from exc
        if not self.fields:
            raise AdapterError("This file contains no editable plain text runs.", "invalid_scope")

    def read_word(self, archive):
        member = "word/document.xml"
        types = read_xml(archive, "[Content_Types].xml")
        if not any(
            t.get("PartName") == "/" + member
            and t.get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            for t in types
        ):
            raise AdapterError("Choose a standard .docx document.", "invalid_source")
        if "word/settings.xml" in archive.namelist():
            protection = read_xml(archive, "word/settings.xml").find(W + "documentProtection")
            if protection is not None and protection.get(W + "enforcement", "").lower() in {
                "1",
                "on",
                "true",
            }:
                raise AdapterError("Choose a Word document with editing enabled.", "invalid_source")
        root = self.parts[member] = read_xml(archive, member)
        if root.tag != W + "document":
            raise AdapterError("Choose a Word document.", "invalid_source")
        self.revision = max(
            (int(n) for n in root.xpath("//@w:id", namespaces={"w": W[1:-1]}) if n.isascii() and n.isdigit()),
            default=0,
        )
        # A Word field can begin in one paragraph and end several paragraphs later.
        field_depth = 0
        field_paragraphs = set()
        for el in root.iter():
            if el.tag == W + "p" and field_depth:
                field_paragraphs.add(el)
            if el.tag == W + "fldChar":
                field_type = el.get(W + "fldCharType")
                field_depth = max(0, field_depth + int(field_type == "begin") - int(field_type == "end"))
        for i, para in enumerate(root.iter(W + "p"), 1):
            if any(
                a.tag in {W + "ins", W + "del", W + "sdt", W + "moveFrom", W + "moveTo"}
                for a in para.iterancestors()
            ):
                continue
            # Complex fields can span runs; never edit their displayed values.
            if para in field_paragraphs or any(
                el.tag in {W + "fldChar", W + "instrText"} for el in para.iter()
            ):
                continue
            for j, run in enumerate(para.findall(W + "r"), 1):
                nodes = run.findall(W + "t")
                if len(nodes) != 1 or any(el.tag not in {W + "rPr", W + "t"} for el in run):
                    continue
                node = nodes[0]
                if node.text and node.text.strip():
                    self.fields[f"/paragraph/{i}/run/{j}"] = (member, node, f"Paragraph {i} · text {j}")

    def read_stories(self, archive):
        if archive.read("mimetype") != MEDIA[".idml"].encode():
            raise AdapterError("Choose an InDesign IDML package.", "invalid_source")
        design = read_xml(archive, "designmap.xml")
        for i, story in enumerate(design.iter(ID + "Story"), 1):
            member = story.get("src", "")
            if not member.startswith("Stories/") or ".." in member.split("/"):
                raise AdapterError("Invalid story reference.", "invalid_source")
            root = self.parts[member] = read_xml(archive, member)
            for j, node in enumerate(root.iter("Content"), 1):
                if (
                    node.getparent().tag == "CharacterStyleRange"
                    and not len(node)
                    and node.text
                    and node.text.strip()
                ):
                    self.fields[f"/story/{i}/text/{j}"] = (member, node, f"Story {i} · text {j}")

    def edit(self, values):
        touched = set()
        for key, value in values.items():
            member, node, _ = self.fields[key]
            if node.text == value:
                continue
            touched.add(member)
            if self.word:
                run = node.getparent()
                for tag, text_tag, text in (("del", "delText", node.text), ("ins", "t", value)):
                    if not text:
                        continue
                    self.revision += 1
                    change = etree.Element(W + tag, {W + "id": str(self.revision), W + "author": "COAT"})
                    styled = deepcopy(run)
                    changed = styled.find(W + "t")
                    changed.tag, changed.text = W + text_tag, text
                    changed.set(SPACE, "preserve")
                    change.append(styled)
                    run.addprevious(change)
                run.getparent().remove(run)
            else:
                node.text = value
        if not touched:
            return self.data
        output = BytesIO()
        with ZipFile(BytesIO(self.data)) as source, ZipFile(output, "w") as dest:
            dest.comment = source.comment
            for item in source.infolist():
                part = self.parts.get(item.filename)
                data = (
                    etree.tostring(part.getroottree(), encoding="UTF-8", xml_declaration=True)
                    if item.filename in touched
                    else source.read(item)
                )
                dest.writestr(item, data)
        return output.getvalue()


class PublicationAdapter(FieldsAdapter):
    def __init__(self, suffix):
        self.suffix = suffix
        self.kind = suffix[1:] + ".text"

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if config != {} or not binding:
            raise AdapterError("Select text in a source document.", "invalid_config")
        path, data = read_source(binding.get("path"))
        if path.suffix.lower() != self.suffix:
            raise AdapterError("Choose the matching document format.", "invalid_source")
        pub = Publication(self.suffix, data)
        keys = binding.get("pointers")
        if (
            not isinstance(keys, list)
            or not 1 <= len(keys) <= MAX_FIELDS
            or any(not isinstance(k, str) or k not in pub.fields for k in keys)
            or len(set(keys)) != len(keys)
        ):
            raise AdapterError(f"Select 1–{MAX_FIELDS} distinct text runs.", "invalid_scope")
        task = FieldsAdapter().prepare(
            {
                "fields": [
                    {"path": k, "value": pub.fields[k][1].text, "label": pub.fields[k][2]} for k in keys
                ]
            },
            {},
        )
        return PreparedTask(
            task.context, task.result_schema, "json.fields", {}, snapshot(path, data, pointers=keys)
        )

    def validate_result(self, context, result, assets):
        super().validate_result(context, result, assets)
        for value in result["values"].values():
            try:
                etree.Element("text").text = value
            except (ValueError, UnicodeError) as exc:
                raise AdapterError("Use valid document text.") from exc
            if any(c in value for c in "\r\n\t"):
                raise AdapterError("Keep each selected text run on one line.")

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        self.validate_result(context, result, assets)
        path, data, check = checked_snapshot(binding)
        pub = Publication(self.suffix, data)
        values = result["values"]
        if set(values) != set(binding["pointers"]):
            raise AdapterError("Return only the invited text.", "scope_violation")
        changes = [
            {"path": pub.fields[k][2], "before": pub.fields[k][1].text, "after": v} for k, v in values.items()
        ]
        return PreparedChange(
            {"kind": self.kind, "changes": changes},
            [check],
            [Write(copy_path(path, operation_id), pub.edit(values), MEDIA[self.suffix])],
        )

    def compose(self, selections, operation_id, export_dir):
        binding = same_source(selections)
        values = unique_changes([s.result["values"] for s in selections])
        fields = [f for s in selections for f in s.context["fields"]]
        return self.plan(
            {"fields": fields},
            dict(binding, pointers=list(values)),
            {"values": values},
            {},
            {},
            operation_id,
            export_dir,
        )
