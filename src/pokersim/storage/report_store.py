"""ReportStore: where tester reports go. Callers depend on the protocol, so a Firestore
implementation can replace the file one without touching the request handler."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pokersim.schemas.report import Report


class ReportStore(Protocol):
    def add(self, report: Report) -> None: ...

    def list(self) -> list[Report]: ...


class MemoryReportStore:
    """Keeps reports in a list; for tests."""

    def __init__(self) -> None:
        self._reports: list[Report] = []

    def add(self, report: Report) -> None:
        self._reports.append(report)

    def list(self) -> list[Report]:
        return list(self._reports)


class JsonlReportStore:
    """One JSON object per line in a file. Fine for local runs; on Cloud Run the disk is not
    persistent, so reports are also written to the log (see the request handler)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def add(self, report: Report) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(report.model_dump_json() + "\n")

    def list(self) -> list[Report]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [Report.model_validate_json(line) for line in lines if line.strip()]
