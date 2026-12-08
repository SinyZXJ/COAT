"""Read-only file helpers for scoped adapters; the kernel owns every write."""

from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path
import re

from coat.contracts import AdapterError, SourceCheck


MAX_SOURCE_BYTES = 4 * 1024 * 1024


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_source(value, limit=MAX_SOURCE_BYTES) -> tuple[Path, bytes]:
    if not isinstance(value, (str, Path)) or not str(value):
        raise AdapterError("A source file path is required.", "invalid_binding")
    try:
        path = Path(value).expanduser().resolve(strict=True)
        if not path.is_file():
            raise AdapterError("The source must be a regular file.", "invalid_binding")
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, AdapterError):
            raise
        raise AdapterError("The source file could not be read.", "invalid_binding") from exc
    if len(data) > limit:
        raise AdapterError(
            f"The source file exceeds the {limit // 1024**2} MiB adapter limit.", "source_too_large"
        )
    return path, data


def snapshot(path: Path, data: bytes, **selection) -> dict:
    """Keep the complete immutable snapshot only in the private binding."""
    return {
        "path": str(path),
        "sha256": digest(data),
        "source_snapshot_base64": base64.b64encode(data).decode("ascii"),
        **selection,
    }


def checked_snapshot(binding: dict) -> tuple[Path, bytes, SourceCheck]:
    if not isinstance(binding, dict):
        raise AdapterError("The stored source binding is invalid.", "invalid_binding")
    encoded, expected = binding.get("source_snapshot_base64"), binding.get("sha256")
    if not isinstance(encoded, str) or len(encoded) > (MAX_SOURCE_BYTES + 2) // 3 * 4:
        raise AdapterError("The stored source snapshot is invalid.", "invalid_binding")
    if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise AdapterError("The stored source digest is invalid.", "invalid_binding")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AdapterError("The stored source snapshot is invalid.", "invalid_binding") from exc
    if len(data) > MAX_SOURCE_BYTES or digest(data) != expected:
        raise AdapterError("The stored source snapshot does not match its digest.", "invalid_binding")
    try:
        path, current = read_source(binding.get("path"))
    except AdapterError as exc:
        raise AdapterError(
            "The source is no longer available. Create a new invitation from the current file.",
            "source_conflict",
            409,
        ) from exc
    if digest(current) != expected:
        raise AdapterError(
            "The source has changed since this invitation was created. Create a new invitation from the current file.",
            "source_conflict",
            409,
        )
    return path, data, SourceCheck(path=path, sha256=expected)


def copy_path(source: Path, operation_id: str) -> Path:
    # Operation IDs come from the kernel, but must never become path fragments.
    if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", operation_id):
        raise AdapterError("The operation identifier is invalid.", "invalid_operation")
    return source.with_name(f"{source.stem}.COAT-{operation_id}{source.suffix}")


def require_no_assets(assets) -> None:
    if not isinstance(assets, dict) or assets:
        raise AdapterError(
            "This task accepts structured content only, without uploaded assets.", "invalid_assets"
        )


def require_no_options(options) -> None:
    if not isinstance(options, dict) or options:
        raise AdapterError("This adapter does not accept placement or scope overrides.", "invalid_options")


def text_value(value, label: str, maximum: int | None = None) -> str:
    if not isinstance(value, str):
        raise AdapterError(f"{label} must be text.")
    if maximum is not None and len(value) > maximum:
        raise AdapterError(f"{label} exceeds its {maximum}-character limit.", "result_too_large")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise AdapterError(f"{label} must contain valid Unicode text.") from exc
    if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
        raise AdapterError(f"{label} contains unsupported control characters.")
    return value
