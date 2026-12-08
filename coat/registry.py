"""Explicit host composition; the collaboration kernel knows no task kinds."""

from importlib.metadata import entry_points
import logging
import re

from .contracts import AdapterError, FileWorkflow


class Registry:
    def __init__(self, adapters=()):
        self._adapters = {}
        self._file_workflows = {}
        self.extension_errors = []
        for adapter in adapters:
            self.register(adapter)

    def register(self, adapter):
        key = (adapter.kind, adapter.version)
        if key in self._adapters:
            raise ValueError(f"Adapter already registered: {key}")
        self._adapters[key] = adapter
        return self

    def get(self, kind, version=1):
        if not isinstance(kind, str) or isinstance(version, bool) or not isinstance(version, int):
            raise AdapterError("An adapter kind and integer version are required.", "unknown_adapter")
        try:
            return self._adapters[(kind, version)]
        except KeyError:
            raise AdapterError("This task adapter/version is not installed.", "unknown_adapter", 400)

    def describe(self):
        return [{"kind": kind, "version": version} for kind, version in sorted(self._adapters)]

    def register_extension(self, adapter):
        workflow = getattr(adapter, "file_workflow", None)
        if (
            not isinstance(workflow, FileWorkflow)
            or not all(
                isinstance(v, str) and 0 < len(v.strip()) <= 100 for v in (workflow.action, workflow.format)
            )
            or not isinstance(workflow.extensions, tuple)
            or not workflow.extensions
            or not all(isinstance(e, str) and re.fullmatch(r"[a-z0-9]{1,16}", e) for e in workflow.extensions)
            or not isinstance(adapter.kind, str)
            or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,79}", adapter.kind)
            or type(adapter.version) is not int
            or adapter.version < 1
            or not all(
                callable(getattr(adapter, name, None))
                for name in ("inspect_source", "prepare", "plan", "validate_result")
            )
        ):
            raise ValueError("Invalid COAT file workflow.")
        self.register(adapter)
        self._file_workflows[adapter.kind, adapter.version] = workflow

    def file_workflows(self):
        return [
            {
                "kind": kind,
                "version": version,
                "action": w.action,
                "format": w.format,
                "extensions": list(w.extensions),
            }
            for (kind, version), w in sorted(self._file_workflows.items())
        ]

    def file_adapter(self, kind, version, suffix):
        adapter = self.get(kind, version)
        workflow = self._file_workflows.get((kind, version))
        if workflow is None or suffix.lower().lstrip(".") not in workflow.extensions:
            raise AdapterError("Choose a matching file for this installed workflow.", "invalid_source")
        return adapter


def default_registry():
    from .adapters.audio import AudioAdapter
    from .adapters.text import TextAdapter
    from .adapters.fields import FieldsAdapter
    from .adapters.table import TableAdapter
    from .adapters.subtitles import SubtitleAdapter
    from .adapters.annotations import AnnotationAdapter
    from .adapters.workbook import WorkbookAdapter
    from .adapters.publications import PublicationAdapter
    from .adapters.replacements import ReplacementAdapter

    registry = Registry(
        [
            AudioAdapter(),
            TextAdapter(),
            FieldsAdapter(),
            TableAdapter(),
            WorkbookAdapter(),
            SubtitleAdapter(),
            AnnotationAdapter(),
            PublicationAdapter(".docx"),
            PublicationAdapter(".idml"),
            ReplacementAdapter("pptx.replace"),
            ReplacementAdapter("pdf.replace"),
            ReplacementAdapter("image.replace"),
        ]
    )
    for point in sorted(entry_points(group="coat.adapters"), key=lambda p: (p.name, p.value)):
        try:
            registry.register_extension(point.load()())
        except Exception:
            logging.getLogger(__name__).exception("Could not load installed COAT extension %s", point.name)
            registry.extension_errors.append(point.name)
    return registry
