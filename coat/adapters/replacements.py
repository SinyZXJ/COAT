"""Return an owner-reviewed presentation, PDF or image as an exact copy of the upload."""

from io import BytesIO
from zipfile import ZipFile

from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

from ..contracts import AdapterError, Asset, PreparedChange, PreparedTask, SourceCheck, Write
from .files import copy_path, digest, read_source, require_no_assets, require_no_options
from .publications import check_package

MAX_BYTES = 24 * 1024**2
MEDIA = {
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


def describe_file(suffix, data):
    try:
        stream = BytesIO(data)
        if MEDIA[suffix].startswith("image/"):
            with Image.open(stream) as image:
                if Image.MIME.get(image.format) != MEDIA[suffix] or image.width * image.height > 40_000_000:
                    raise AdapterError("Choose an image of the requested format up to 40 megapixels.")
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
                return f"{image.format} · {image.width} × {image.height} px"
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise AdapterError("Choose a PDF file.")
            document = PdfReader(stream)
            if document.is_encrypted:
                raise AdapterError("Choose a PDF without password protection.")
            count = len(document.pages)
            unit = "page"
        else:
            with ZipFile(stream) as archive:
                check_package(archive)
                if archive.testzip() is not None:
                    raise AdapterError("The presentation is damaged.")
            slides = Presentation(stream).slides
            count = len(slides)
            for slide in slides:
                _ = slide.shapes
            unit = "slide"
        if not count:
            raise AdapterError("Choose a document containing at least one page or slide.")
        return f"{count} {unit}{'s' if count != 1 else ''}"
    except AdapterError:
        raise
    except Exception as exc:
        # Each native parser has several distinct errors for incomplete containers.
        raise AdapterError(
            f"Could not read this {suffix[1:].upper()} file. Check its format and try again."
        ) from exc


class ReplacementAdapter:
    version = 1

    def __init__(self, kind):
        self.kind = kind

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if config != {} or not binding:
            raise AdapterError("Select a file to share.", "invalid_config")
        path, data = read_source(binding.get("path"), MAX_BYTES)
        suffix = path.suffix.lower()
        if suffix not in MEDIA or self.kind != (
            "image.replace" if MEDIA[suffix].startswith("image/") else suffix[1:] + ".replace"
        ):
            raise AdapterError("Choose the matching source format.", "invalid_source")
        context = {
            "name": path.name,
            "suffix": suffix,
            "media_type": MEDIA[suffix],
            "description": describe_file(suffix, data),
            "max_bytes": MAX_BYTES,
            "sha256": digest(data),
        }
        schema = {
            "type": "object",
            "properties": {"file": {"type": "string", "enum": ["revision"]}},
            "additionalProperties": False,
            "required": ["file"],
        }
        return PreparedTask(
            context,
            schema,
            "file.replace",
            {"original": Asset(data, MEDIA[suffix])},
            {"path": str(path), "sha256": digest(data)},
        )

    def validate_result(self, context, result, assets):
        if result != {"file": "revision"} or set(assets) != {"revision"}:
            raise AdapterError("Attach one replacement file.")
        asset = assets["revision"]
        if asset.media_type != context["media_type"] or not 0 < asset.size <= MAX_BYTES:
            raise AdapterError("Use the requested file format, up to 24 MiB.")
        if asset.sha256 == context["sha256"]:
            raise AdapterError("The upload is identical to the original. Choose the revised file.")
        return describe_file(context["suffix"], asset.data)

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        after = self.validate_result(context, result, assets)
        try:
            path, data = read_source(binding["path"], MAX_BYTES)
        except AdapterError as exc:
            raise AdapterError(
                "The original is no longer available. Create a new invitation.", "source_conflict", 409
            ) from exc
        if digest(data) != binding["sha256"]:
            raise AdapterError(
                "The original changed. Create a new invitation from the current file.", "source_conflict", 409
            )
        return PreparedChange(
            {
                "kind": self.kind,
                "file": context["name"],
                "before": context["description"],
                "after": after,
                "action": "Return revised file",
            },
            [SourceCheck(path, binding["sha256"])],
            [Write(copy_path(path, operation_id), assets["revision"].content, context["media_type"])],
        )
