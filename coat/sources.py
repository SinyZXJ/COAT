"""Owner-only source selection. Guests never receive paths or private snapshots."""

import base64
import json
from pathlib import Path
import subprocess
import os
import sys

from .kernel import KernelError
from .adapters.files import MAX_SOURCE_BYTES, read_source
from .adapters.publications import Publication
from .adapters.replacements import MAX_BYTES, MEDIA, describe_file
from .adapters.table import parse_table
from .adapters.subtitles import parse_cues
from .adapters.annotations import dimensions
from .adapters.audition import inspect_session


class Sources:
    def __init__(self, store, root):
        self.store = store
        self.root = Path(root).expanduser().resolve(strict=True)
        if self.root.is_file():
            self.root = self.root.parent

    def path(self, value):
        try:
            path = Path(value or self.root).expanduser().resolve(strict=True)
            path.relative_to(self.root)
            return path
        except (OSError, ValueError, TypeError):
            raise KernelError("Choose a file inside the open folder.", "invalid_source", 400)

    def browse(self, value=None):
        path = self.path(value)
        if not path.is_dir():
            raise KernelError("Choose a folder.")
        entries = []
        for p in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold())):
            if p.name.startswith(".") or p.is_symlink():
                continue
            entries.append({"name": p.name, "path": str(p), "directory": p.is_dir()})
            if len(entries) >= 500:
                break
        return {
            "path": str(path),
            "parent": str(path.parent) if path != self.root else None,
            "entries": entries,
        }

    def inspect(self, value, extension=None):
        path = self.path(value)
        if extension is not None:
            if not isinstance(extension, dict) or set(extension) != {"kind", "version"}:
                raise KernelError("Choose an installed workflow.")
            adapter = self.store.registry.file_adapter(extension["kind"], extension["version"], path.suffix)
            description = adapter.inspect_source(path)
            if not isinstance(description, str) or not description.strip() or len(description) > 100000:
                raise KernelError("The extension did not describe the scope to share.")
            return {
                "path": str(path),
                "name": path.name,
                "kind": adapter.kind,
                "extension": extension,
                "description": description,
            }
        if path.suffix.lower() == ".sesx":
            return {
                "path": str(path),
                "name": path.name,
                "kind": "audio.record",
                "session": inspect_session(path),
            }
        suffix = path.suffix.lower()
        path, data = read_source(path, MAX_BYTES if suffix in MEDIA else MAX_SOURCE_BYTES)
        result = {"path": str(path), "name": path.name}
        if suffix in (".docx", ".idml"):
            pub = Publication(suffix, data)
            return result | {
                "kind": suffix[1:] + ".text",
                "fields": [
                    {"path": key, "label": label, "value": node.text}
                    for key, (_, node, label) in pub.fields.items()
                ],
            }
        if suffix in (".pptx", ".pdf"):
            return result | {"kind": suffix[1:] + ".replace", "description": describe_file(suffix, data)}
        if path.suffix.lower() == ".xlsx":
            from .adapters.workbook import Workbook

            fields = [
                {"path": key, "label": label, "value": value}
                for key, (_, _, value, label) in Workbook(data).fields.items()
            ]
            return result | {"kind": "xlsx.cells", "fields": fields}
        if path.suffix.lower() in (".png", ".jpg", ".jpeg"):
            width, height, media = dimensions(data)
            return result | {
                "kind": "image.annotate",
                "width": width,
                "height": height,
                "media_type": media,
                "can_annotate": len(data) <= MAX_SOURCE_BYTES,
            }
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise KernelError(
                "This file has no supported collaboration editor.", "unsupported_source", 400
            ) from exc
        if path.suffix.lower() == ".json":
            value = json.loads(text.lstrip("\ufeff"))
            fields = []

            def walk(obj, prefix=""):
                if isinstance(obj, dict):
                    for key, val in obj.items():
                        walk(val, prefix + "/" + key.replace("~", "~0").replace("/", "~1"))
                elif not isinstance(obj, list):
                    fields.append({"path": prefix, "value": obj})

            walk(value)
            return result | {"kind": "json.fields", "fields": fields}
        if path.suffix.lower() == ".csv":
            return result | {"kind": "csv.cells", "rows": parse_table(data)}
        if path.suffix.lower() in (".srt", ".vtt"):
            return result | {"kind": "subtitle.cues", "cues": parse_cues(text.lstrip("\ufeff"))}
        return result | {"kind": "text.replace", "text": text}

    def create(self, body):
        if set(body) - {
            "path",
            "scope",
            "config",
            "title",
            "instructions",
            "guide_path",
            "expires_at",
            "workflow",
            "extension",
        }:
            raise KernelError("Unknown source task field.")
        source = self.inspect(body.get("path"), body.get("extension"))
        scope = body.get("scope", {})
        if not isinstance(scope, dict):
            raise KernelError("Select a source range.")
        kind = source["kind"]
        workflow = body.get("workflow", kind)
        if workflow != kind:
            if kind != "image.annotate" or workflow != "image.replace":
                raise KernelError("Choose a workflow supported by this file.")
            kind = workflow
        if kind.endswith(".replace") and kind != "text.replace" and scope:
            raise KernelError("A replacement invitation shares the entire file.")
        payload = {
            "kind": kind,
            "title": body.get("title") or source["name"],
            "instructions": body.get("instructions", ""),
            "config": body.get("config", {}),
        }
        if body.get("expires_at"):
            payload["expires_at"] = body["expires_at"]
        binding = {"path": source["path"]}
        if "extension" in source:
            if scope or payload["config"] or workflow != kind or body.get("guide_path"):
                raise KernelError("Use the file scope defined by this extension.")
            payload["adapter_version"] = source["extension"]["version"]
            return self.store.create_task(payload, binding=binding)
        if kind == "text.replace":
            binding.update(start=scope.get("start"), end=scope.get("end"))
        elif kind in ("json.fields", "xlsx.cells", "docx.text", "idml.text"):
            binding["pointers"] = scope.get("pointers")
        elif kind == "csv.cells":
            binding["cells"] = scope.get("cells")
        elif kind == "subtitle.cues":
            binding["cue_ids"] = scope.get("cue_ids")
        elif kind == "audio.record":
            binding = {"session_path": source["path"], "start_seconds": scope.get("start_seconds", 0)}
            guide = self.path(body.get("guide_path"))
            if guide.stat().st_size > 24 * 1024 * 1024:
                raise KernelError("Guide exceeds 24 MiB.")
            payload["assets"] = {
                "guide.wav": {
                    "media_type": "audio/wav",
                    "data_base64": base64.b64encode(guide.read_bytes()).decode(),
                }
            }
        return self.store.create_task(payload, binding=binding)

    def open_output(self, operation_id, index):
        operation = self.store.get_operation(operation_id)
        if operation["status"] != "applied":
            raise KernelError("Finish delivery before opening its output.", "operation_conflict", 409)
        try:
            path = operation["outputs"][int(index)]["path"]
        except (ValueError, IndexError, TypeError):
            raise KernelError("Output not found.")
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(
                ["open" if sys.platform == "darwin" else "xdg-open", path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return {"opened": True}
