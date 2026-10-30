"""Image annotations are a sidecar, with coordinates in source-image pixels."""

import io
import json
from PIL import Image, UnidentifiedImageError
from coat.contracts import AdapterError, Asset, PreparedTask, PreparedChange, Write
from .files import read_source, snapshot, checked_snapshot, require_no_assets, require_no_options
from .compose import same_source


def dimensions(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in ("PNG", "JPEG"):
                raise AdapterError("Choose a PNG or JPEG image.")
            width, height = image.size
            image.verify()
            return width, height, "image/png" if image.format == "PNG" else "image/jpeg"
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise AdapterError("The image could not be read.", "invalid_source") from exc


class AnnotationAdapter:
    kind = "image.annotate"
    version = 1

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if config or not binding:
            raise AdapterError("Choose an image to annotate.")
        path, data = read_source(binding.get("path"))
        width, height, media = dimensions(data)
        box = {
            "type": "object",
            "properties": {
                "x": {"type": "number", "minimum": 0, "maximum": width},
                "y": {"type": "number", "minimum": 0, "maximum": height},
                "width": {"type": "number", "minimum": 1, "maximum": width},
                "height": {"type": "number", "minimum": 1, "maximum": height},
                "label": {"type": "string", "minLength": 1, "maxLength": 2000},
            },
            "required": ["x", "y", "width", "height", "label"],
            "additionalProperties": False,
        }
        schema = {
            "type": "object",
            "properties": {"annotations": {"type": "array", "items": box, "minItems": 1, "maxItems": 100}},
            "required": ["annotations"],
            "additionalProperties": False,
        }
        return PreparedTask(
            {"width": width, "height": height, "image": "image"},
            schema,
            self.kind,
            {"image": Asset(data, media)},
            snapshot(path, data),
        )

    def validate_result(self, context, result, assets):
        require_no_assets(assets)
        if set(result) != {"annotations"} or not isinstance(result["annotations"], list):
            raise AdapterError("Provide annotations.")
        for a in result["annotations"]:
            if a["x"] + a["width"] > context["width"] or a["y"] + a["height"] > context["height"]:
                raise AdapterError("An annotation extends beyond the image.", "scope_violation")

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        self.validate_result(context, result, assets)
        source, data, check = checked_snapshot(binding)
        output = source.with_name(source.stem + ".COAT-" + operation_id + ".annotations.json")
        document = {
            "image": source.name,
            "image_sha256": check.sha256,
            "width": context["width"],
            "height": context["height"],
            "annotations": result["annotations"],
        }
        return PreparedChange(
            {"kind": self.kind, "annotations": result["annotations"], "count": len(result["annotations"])},
            [check],
            [
                Write(
                    output,
                    (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode(),
                    "application/json",
                )
            ],
        )

    def compose(self, selections, operation_id, export_dir):
        same_source(selections)
        all_items = []
        for i in selections:
            self.plan(i.context, i.binding, i.result, i.assets, i.options, operation_id, export_dir)
            all_items.extend(
                dict(a, contributor=i.contributor, submission_id=i.submission_id)
                for a in i.result["annotations"]
            )
        first = selections[0]
        return self.plan(
            first.context, first.binding, {"annotations": all_items}, {}, {}, operation_id, export_dir
        )
