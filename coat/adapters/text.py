"""Replace one explicit UTF-8 text interval without touching its surroundings.

Selectors use zero-based Python Unicode code points: [start, end). Newlines
are not normalized, so CRLF counts as two code points. A UTF-8 BOM, when
present, decodes as U+FEFF and counts as one code point. The private snapshot
preserves exact bytes; guest context contains only the selected text.
"""

from __future__ import annotations

from pathlib import Path

from coat.contracts import AdapterError, PreparedChange, PreparedTask, Write
from .files import (
    checked_snapshot,
    copy_path,
    read_source,
    require_no_assets,
    require_no_options,
    snapshot,
    text_value,
)


MAX_REPLACEMENT_LENGTH = 100_000
DEFAULT_MAX_LENGTH = 20_000


def _decode(data: bytes) -> str:
    try:
        return text_value(data.decode("utf-8"), "Source text")
    except UnicodeDecodeError as exc:
        raise AdapterError("The source must be a UTF-8 text file.", "invalid_source") from exc


def _selection(binding: dict, text: str) -> tuple[int, int]:
    start, end = binding.get("start"), binding.get("end")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
        raise AdapterError("Choose a nonempty [start, end) interval in Unicode code points.", "invalid_scope")
    return start, end


class TextAdapter:
    kind = "text.replace"
    version = 1

    def prepare(self, config, assets, binding=None) -> PreparedTask:
        require_no_assets(assets)
        if not isinstance(config, dict) or set(config) - {"text", "max_length"}:
            raise AdapterError("Text task configuration accepts text and max_length only.", "invalid_config")
        limit = config.get("max_length", DEFAULT_MAX_LENGTH)
        if type(limit) is not int or not 1 <= limit <= MAX_REPLACEMENT_LENGTH:
            raise AdapterError("max_length must be an integer from 1 to 100000.", "invalid_config")
        if binding is not None:
            if not isinstance(binding, dict):
                raise AdapterError("The text source binding must be an object.", "invalid_binding")
            path, data = read_source(binding.get("path"))
            full_text = _decode(data)
            start, end = _selection(binding, full_text)
            selected = full_text[start:end]
            private = snapshot(path, data, start=start, end=end, offset_unit="unicode_codepoints")
        else:
            selected = text_value(config.get("text"), "Selected text", MAX_REPLACEMENT_LENGTH)
            private = None
        if len(selected) > MAX_REPLACEMENT_LENGTH:
            raise AdapterError("Choose at most 100000 characters for a text invitation.", "scope_too_large")
        context = {"text": selected, "max_length": limit, "offset_unit": "unicode_codepoints"}
        schema = {
            "type": "object",
            "properties": {"replacement": {"type": "string", "maxLength": limit}},
            "required": ["replacement"],
            "additionalProperties": False,
        }
        return PreparedTask(
            context=context, result_schema=schema, workspace=self.kind, assets={}, binding=private
        )

    def validate_result(self, context, result, assets) -> None:
        require_no_assets(assets)
        if not isinstance(result, dict) or set(result) != {"replacement"}:
            raise AdapterError("Submit exactly one replacement text field.", "invalid_result")
        text_value(result["replacement"], "Replacement", context["max_length"])

    def plan(
        self, context, binding, result, assets, options, operation_id, export_dir: Path
    ) -> PreparedChange:
        require_no_options(options)
        self.validate_result(context, result, assets)
        replacement = result["replacement"]
        checks = []
        summary = {
            "kind": self.kind,
            "before": context["text"],
            "after": replacement,
            "changed": context["text"] != replacement,
            "offset_unit": "unicode_codepoints",
        }
        if binding is None:
            output = Path(export_dir) / "result.txt"
            output_bytes = replacement.encode("utf-8")
            summary["scope"] = {"type": "standalone_text"}
        else:
            source, original, check = checked_snapshot(binding)
            full_text = _decode(original)
            start, end = _selection(binding, full_text)
            if full_text[start:end] != context["text"]:
                raise AdapterError(
                    "The selected text no longer matches the private snapshot.", "invalid_binding"
                )
            byte_start = len(full_text[:start].encode("utf-8"))
            byte_end = len(full_text[:end].encode("utf-8"))
            prefix, suffix = original[:byte_start], original[byte_end:]
            output_bytes = prefix + replacement.encode("utf-8") + suffix
            output = copy_path(source, operation_id)
            checks = [check]
            summary["scope"] = {
                "type": "text_interval",
                "start": start,
                "end": end,
                "outside_bytes_preserved": True,
            }
        return PreparedChange(
            summary=summary,
            checks=checks,
            writes=[Write(path=output, data=output_bytes, media_type="text/plain; charset=utf-8")],
        )

    def compose(self, selections, operation_id, export_dir):
        from .compose import same_source

        binding = same_source(selections)
        source, data, check = checked_snapshot(binding)
        original = _decode(data)
        edits = []
        for item in selections:
            self.plan(
                item.context, item.binding, item.result, item.assets, item.options, operation_id, export_dir
            )
            start, end = _selection(item.binding, original)
            edits.append((start, end, item.result["replacement"]))
        edits.sort()
        if any(a[1] > b[0] for a, b in zip(edits, edits[1:])):
            raise AdapterError(
                "The selected text contributions overlap. Select one for each passage.",
                "composition_conflict",
                409,
            )
        output = original
        for start, end, replacement in reversed(edits):
            output = output[:start] + replacement + output[end:]
        return PreparedChange(
            {
                "kind": self.kind,
                "changes": [{"path": f"{a}:{b}", "before": original[a:b], "after": v} for a, b, v in edits],
            },
            [check],
            [Write(copy_path(source, operation_id), output.encode("utf-8"), "text/plain; charset=utf-8")],
        )


Adapter = TextAdapter
