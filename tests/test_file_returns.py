from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml import etree
from PIL import Image

from coat.adapters.publications import Publication, PublicationAdapter, W
from coat.adapters.replacements import ReplacementAdapter
from coat.contracts import AdapterError, Asset


def picture(color, fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (20, 10), color).save(stream, format=fmt)
    return stream.getvalue()


def test_image_revision_validates_content_and_source_version(tmp_path):
    path = tmp_path / "photo.png"
    path.write_bytes(picture("white"))
    adapter = ReplacementAdapter("image.replace")
    task = adapter.prepare({}, {}, {"path": str(path)})
    result = {"file": "revision"}
    for data in (picture("red", "JPEG"), path.read_bytes()):
        with pytest.raises(AdapterError):
            adapter.validate_result(task.context, result, {"revision": Asset(data, "image/png")})
    replacement = {"revision": Asset(picture("black"), "image/png")}
    adapter.validate_result(task.context, result, replacement)
    path.write_bytes(picture("blue"))
    with pytest.raises(AdapterError) as error:
        adapter.plan(task.context, task.binding, result, replacement, {}, "review", tmp_path)
    assert error.value.status == 409
    assert not list(tmp_path.glob("*.COAT-*"))


def word_package(protected=False):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "word/document.xml",
            f'''<w:document xmlns:w="{W[1:-1]}"><w:body>
          <w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r></w:p>
          <w:p><w:r><w:t>Generated text</w:t></w:r></w:p>
          <w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>
          <w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Invited</w:t></w:r><w:r><w:t>Private</w:t></w:r></w:p>
          </w:body></w:document>''',
        )
        if protected:
            archive.writestr(
                "word/settings.xml",
                f'<w:settings xmlns:w="{W[1:-1]}"><w:documentProtection w:enforcement="1"/></w:settings>',
            )
    return buffer.getvalue()


def test_word_scope_preserves_style_and_dynamic_fields(tmp_path):
    with pytest.raises(AdapterError):
        Publication(".docx", word_package(protected=True))
    source = tmp_path / "brief.docx"
    source.write_bytes(word_package())
    publication = Publication(".docx", source.read_bytes())
    assert [node.text for _, node, _ in publication.fields.values()] == ["Invited", "Private"]
    key, other = publication.fields
    adapter = PublicationAdapter(".docx")
    task = adapter.prepare({}, {}, {"path": str(source), "pointers": [key]})
    assert len(task.context["fields"]) == 1 and not task.assets
    with pytest.raises(AdapterError):
        adapter.validate_result(task.context, {"values": {key: "A", other: "B"}}, {})
    result = {"values": {key: " 修订 & café "}}
    plan = adapter.plan(task.context, task.binding, result, {}, {}, "review", tmp_path)
    with ZipFile(BytesIO(plan.writes[0].data)) as archive:
        doc = etree.fromstring(archive.read("word/document.xml"))
    for tag in ("ins", "del"):
        assert doc.find(".//" + W + tag + "/" + W + "r/" + W + "rPr/" + W + "b") is not None
    assert doc.find(".//" + W + "ins/" + W + "r/" + W + "t").text == " 修订 & café "
