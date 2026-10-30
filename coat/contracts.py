"""Versioned, transport-independent collaboration adapter contracts.

Adapters are trusted local Python code registered by the host. Task content is
untrusted data; neither schemas nor requests can load code or select file paths.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class AdapterError(ValueError):
    def __init__(self, message, code="invalid_result", status=400):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass(frozen=True)
class Asset:
    data: bytes
    media_type: str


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
    data: bytes
    media_type: str = "application/octet-stream"


@dataclass(frozen=True)
class PreparedChange:
    summary: dict
    checks: list[SourceCheck]
    writes: list[Write]


class Adapter(Protocol):
    kind: str
    version: int

    def prepare(self, config: dict, assets: dict[str, Asset], binding: dict | None = None) -> PreparedTask: ...
    def validate_result(self, context: dict, result: dict, assets: dict[str, Asset]) -> None: ...
    def plan(self, context: dict, binding: dict | None, result: dict,
             assets: dict[str, Asset], options: dict, operation_id: str,
             export_dir: Path) -> PreparedChange: ...
