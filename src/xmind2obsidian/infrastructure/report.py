"""Structured results and the JSON conversion report."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .file_writer import atomic_write_text


@dataclass(slots=True)
class FileResult:
    source: str
    status: str = "success"  # success | failed
    sheets: int = 0
    nodes: int = 0
    relationships: int = 0
    outputs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0

    @property
    def success(self) -> bool:
        return self.status == "success"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "status": self.status,
            "sheets": self.sheets,
            "nodes": self.nodes,
            "relationships": self.relationships,
            "outputs": list(self.outputs),
            "warnings": list(self.warnings),
            "error": self.error,
            "duration_ms": self.duration_ms,
        }


@dataclass(slots=True)
class BatchResult:
    total_files: int
    results: list[FileResult] = field(default_factory=list)
    output_dir: str = ""
    mode: str = "tree"
    warnings: list[str] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return sum(1 for result in self.results if result.success)

    @property
    def failed_count(self) -> int:
        return sum(1 for result in self.results if not result.success)

    @property
    def outputs(self) -> list[str]:
        return [output for result in self.results for output in result.outputs]

    def failed_results(self) -> list[FileResult]:
        return [result for result in self.results if not result.success]

    def to_dict(self) -> dict:
        return {
            "total_files": self.total_files,
            "success": self.success_count,
            "failed": self.failed_count,
            "mode": self.mode,
            "output_dir": self.output_dir,
            "warnings": list(self.warnings),
            "results": [result.to_dict() for result in self.results],
        }


def write_json_report(batch: BatchResult, path: str | Path) -> Path:
    payload = json.dumps(batch.to_dict(), ensure_ascii=False, indent=2) + "\n"
    return atomic_write_text(Path(path), payload, overwrite=True)
