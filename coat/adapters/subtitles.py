"""SRT and WebVTT cue text editing; timing and unrelated bytes are preserved."""

import re
from coat.contracts import AdapterError, PreparedTask, PreparedChange, Write
from .files import (
    read_source,
    snapshot,
    checked_snapshot,
    copy_path,
    require_no_assets,
    require_no_options,
    text_value,
)
from .compose import same_source, unique_changes

TIMING = re.compile(
    r"^(?P<start>(?:\d{2,}:)?\d{2}:\d{2}[,.]\d{3})[ \t]+-->[ \t]+(?P<end>(?:\d{2,}:)?\d{2}:\d{2}[,.]\d{3})(?:[^\r\n]*)$",
    re.M,
)


def seconds(value):
    parts = value.replace(",", ".").split(":")
    return sum(float(p) * 60**i for i, p in enumerate(reversed(parts)))


def parse_cues(text):
    cues = []
    # Blocks retain source offsets, including CRLF and any WebVTT headers.
    for block in re.finditer(r"[^\r\n][\s\S]*?(?=\r?\n\r?\n|\Z)", text):
        value = block.group()
        lines = value.splitlines(keepends=True)
        timing = next((i for i, line in enumerate(lines[:2]) if TIMING.fullmatch(line.rstrip("\r\n"))), None)
        if timing is None:
            if value.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
                continue
            raise AdapterError("Invalid subtitle cue or unsupported subtitle header.", "invalid_source")
        match = TIMING.fullmatch(lines[timing].rstrip("\r\n"))
        if seconds(match["start"]) >= seconds(match["end"]):
            raise AdapterError("Subtitle cue must end after it starts.", "invalid_source")
        start = block.start() + sum(len(line) for line in lines[: timing + 1])
        end = block.end()
        while end > start and text[end - 1] in "\r\n":
            end -= 1
        cues.append(
            {
                "id": str(len(cues) + 1),
                "start": match["start"],
                "end": match["end"],
                "text": text[start:end],
                "a": start,
                "b": end,
            }
        )
    if not cues:
        raise AdapterError("No subtitle cues found.", "invalid_source")
    return cues


class SubtitleAdapter:
    kind = "subtitle.cues"
    version = 1

    def prepare(self, config, assets, binding=None):
        require_no_assets(assets)
        if config or not binding:
            raise AdapterError("Select cues from a saved SRT or VTT file.")
        path, data = read_source(binding.get("path"))
        if path.suffix.lower() not in (".srt", ".vtt"):
            raise AdapterError("Choose an SRT or VTT file.")
        try:
            cues = parse_cues(data.decode("utf-8-sig"))
        except UnicodeError:
            raise AdapterError("Subtitles must be UTF-8.")
        ids = binding.get("cue_ids", [])
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 128
            or len(set(ids)) != len(ids)
            or not set(ids) <= {c["id"] for c in cues}
        ):
            raise AdapterError("Select 1–128 distinct cue identifiers.", "invalid_scope")
        shared = [{k: v for k, v in c.items() if k not in ("a", "b")} for c in cues if c["id"] in ids]
        schema = {
            "type": "object",
            "properties": {
                "values": {
                    "type": "object",
                    "properties": {i: {"type": "string", "maxLength": 4000} for i in ids},
                    "required": ids,
                    "additionalProperties": False,
                }
            },
            "required": ["values"],
            "additionalProperties": False,
        }
        return PreparedTask({"cues": shared}, schema, self.kind, {}, snapshot(path, data, cue_ids=ids))

    def validate_result(self, context, result, assets):
        require_no_assets(assets)
        if (
            set(result) != {"values"}
            or not isinstance(result["values"], dict)
            or set(result["values"]) != {c["id"] for c in context["cues"]}
        ):
            raise AdapterError("Return text for exactly the invited cues.", "scope_violation")
        for value in result["values"].values():
            text_value(value, "Cue text", 4000)
            if "\n\n" in value.replace("\r\n", "\n") or "-->" in value:
                raise AdapterError("Cue text cannot introduce new cue blocks or timing lines.")

    def plan(self, context, binding, result, assets, options, operation_id, export_dir):
        require_no_options(options)
        self.validate_result(context, result, assets)
        source, data, check = checked_snapshot(binding)
        text = data.decode("utf-8-sig")
        cues = parse_cues(text)
        if set(result["values"]) != set(binding["cue_ids"]):
            raise AdapterError("Cue selection changed.", "scope_violation")
        changes = []
        newline = "\r\n" if "\r\n" in text else "\n"
        for c in reversed(cues):
            if c["id"] in result["values"]:
                value = result["values"][c["id"]].replace("\r\n", "\n").replace("\n", newline)
                changes.append({"path": c["id"], "before": c["text"], "after": value})
                text = text[: c["a"]] + value + text[c["b"] :]
        encoded = text.encode("utf-8")
        if data.startswith(b"\xef\xbb\xbf"):
            encoded = b"\xef\xbb\xbf" + encoded
        return PreparedChange(
            {"kind": self.kind, "changes": list(reversed(changes))},
            [check],
            [Write(copy_path(source, operation_id), encoded, "text/plain; charset=utf-8")],
        )

    def compose(self, selections, operation_id, export_dir):
        binding = same_source(selections)
        for i in selections:
            self.plan(i.context, i.binding, i.result, i.assets, i.options, operation_id, export_dir)
        values = unique_changes([i.result["values"] for i in selections])
        return self.plan(
            {"cues": [c for i in selections for c in i.context["cues"]]},
            dict(binding, cue_ids=list(values)),
            {"values": values},
            {},
            {},
            operation_id,
            export_dir,
        )
