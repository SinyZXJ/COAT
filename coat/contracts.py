"""Versioned, transport-independent collaboration adapter contracts.

Adapters are trusted local Python code registered by the host. Task content is
untrusted data; neither schemas nor requests can load code or select file paths.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol
import hashlib


class AdapterError(ValueError):
    def __init__(self, message, code="invalid_result", status=400):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass(frozen=True)
class FileWorkflow:
    """Owner-facing entry for a trusted installed adapter with inspect_source(path)."""

    action: str
    format: str
    extensions: tuple[str, ...]


@dataclass(frozen=True)
class Asset:
    content: bytes | Path
    media_type: str

    @property
    def data(self):
        return self.content.read_bytes() if isinstance(self.content, Path) else self.content

    @property
    def size(self):
        return self.content.stat().st_size if isinstance(self.content, Path) else len(self.content)

    @property
    def sha256(self):
        if isinstance(self.content, Path):
            from .kernel.publisher import digest

            return digest(self.content)
        return hashlib.sha256(self.content).hexdigest()


@dataclass(frozen=True)
class PreparedTask:
    context: dict
    result_schema: dict
    workspace: str
    assets: dict[str, Asset] = field(default_factory=dict)
    binding: dict | None = None


@dataclass(frozen=True)
class SourceCheck:
    path: Path
    sha256: str


@dataclass(frozen=True)
class Write:
    path: Path
    data: bytes | Path
    media_type: str = "application/octet-stream"


@dataclass(frozen=True)
class PreparedChange:
    summary: dict
    checks: list[SourceCheck]
    writes: list[Write]


class Adapter(Protocol):
    kind: str
    version: int

    def prepare(
        self, config: dict, assets: dict[str, Asset], binding: dict | None = None
    ) -> PreparedTask: ...
    def validate_result(self, context: dict, result: dict, assets: dict[str, Asset]) -> None: ...
    def plan(
        self,
        context: dict,
        binding: dict | None,
        result: dict,
        assets: dict[str, Asset],
        options: dict,
        operation_id: str,
        export_dir: Path,
    ) -> PreparedChange: ...


@dataclass(frozen=True)
class Selection:
    task_id: str
    submission_id: str
    context: dict
    binding: dict | None
    result: dict
    assets: dict[str, Asset]
    contributor: str
    options: dict = field(default_factory=dict)
