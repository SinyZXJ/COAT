"""Explicit host composition; the collaboration kernel knows no task kinds."""

from .contracts import AdapterError


class Registry:
    def __init__(self, adapters=()):
        self._adapters = {}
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


def default_registry():
    from .adapters.audio import AudioAdapter
    from .adapters.text import TextAdapter
    from .adapters.fields import FieldsAdapter
    from .adapters.table import TableAdapter
    from .adapters.subtitles import SubtitleAdapter
    from .adapters.annotations import AnnotationAdapter

    return Registry(
        [
            AudioAdapter(),
            TextAdapter(),
            FieldsAdapter(),
            TableAdapter(),
            SubtitleAdapter(),
            AnnotationAdapter(),
        ]
    )
