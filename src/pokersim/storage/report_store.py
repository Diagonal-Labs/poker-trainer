"""ReportStore: where tester reports go. Callers depend on the protocol, so a Firestore
implementation can replace the file one without touching the request handler."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any, Protocol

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


class FirestoreReportStore:
    """Reports as documents in a Firestore collection (one document per report, keyed by id).
    Cloud Run has no persistent disk, so this is the durable copy there. The client is created on
    first use so the app starts without Google libraries or credentials when this is not used."""

    def __init__(self, collection: str = "reports", client: Any = None) -> None:
        self.collection = collection
        self._client: Any = client

    def _reports(self) -> Any:
        if self._client is None:
            # Loaded by name: the library is an optional extra, absent from the dev environment.
            self._client = importlib.import_module("google.cloud.firestore").Client()
        return self._client.collection(self.collection)

    def add(self, report: Report) -> None:
        self._reports().document(report.id).set(report.model_dump(mode="json"))

    def list(self) -> list[Report]:
        docs = self._reports().order_by("receivedAt").stream()
        return [Report.model_validate(doc.to_dict()) for doc in docs]
