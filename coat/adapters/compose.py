"""Shared composition checks; edit semantics remain in each adapter."""

from coat.contracts import AdapterError


def same_source(selections, *, path_key="path", version_key="sha256"):
    first = selections[0].binding
    if first is None:
        raise AdapterError(
            "Create source-bound tasks to compose multiple contributions.", "composition_conflict", 409
        )
    identity = (first.get(path_key), first.get(version_key))
    if not all(
        s.binding and (s.binding.get(path_key), s.binding.get(version_key)) == identity for s in selections
    ):
        raise AdapterError(
            "Contributions must refer to the same source version.", "composition_conflict", 409
        )
    return first


def unique_changes(changes):
    merged = {}
    for values in changes:
        overlap = merged.keys() & values.keys()
        if overlap:
            raise AdapterError(
                "Contributions overlap at "
                + ", ".join(sorted(overlap))
                + ". Select one contribution for this scope.",
                "composition_conflict",
                409,
            )
        merged.update(values)
    return merged
