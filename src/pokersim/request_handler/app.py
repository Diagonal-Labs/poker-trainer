"""FastAPI application factory: the JSON API and the static web table."""

from __future__ import annotations

import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from pokersim import __version__
from pokersim.request_handler import hand_service
from pokersim.request_handler.models import HandRequest, HandResponse
from pokersim.schemas.report import Report, ReportIn
from pokersim.storage.report_store import FirestoreReportStore, JsonlReportStore, ReportStore

log = logging.getLogger("pokersim")


def _project_root() -> Path:
    """The folder holding data/ and frontend/: POKERSIM_ROOT, else the working directory, else the
    source checkout. The Docker image runs from /app with both folders copied in."""
    configured = os.environ.get("POKERSIM_ROOT")
    if configured:
        return Path(configured)
    if (Path.cwd() / "data").is_dir():
        return Path.cwd()
    return Path(__file__).resolve().parents[3]


ROOT = _project_root()
DATA = ROOT / "data"
FRONTEND = ROOT / "frontend"


def _default_report_store() -> ReportStore:
    # POKERSIM_REPORT_STORE=firestore on Cloud Run; the local default is a file.
    if os.environ.get("POKERSIM_REPORT_STORE") == "firestore":
        return FirestoreReportStore(os.environ.get("POKERSIM_REPORTS_COLLECTION", "reports"))
    return JsonlReportStore(
        Path(os.environ.get("POKERSIM_REPORTS_PATH", ROOT / "var" / "reports.jsonl"))
    )


def create_app(
    data_dir: Path = DATA,
    frontend_dir: Path = FRONTEND,
    report_store: ReportStore | None = None,
) -> FastAPI:
    app = FastAPI(title="pokersim", version=__version__)
    reports = report_store if report_store is not None else _default_report_store()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        # Log the traceback (Cloud Run collects stdout/stderr) and give the page a short message.
        log.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)

    @app.get("/health")
    def health() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"status": "ok", "version": __version__}

    @app.get("/api/personas")
    def personas() -> list[dict[str, object]]:  # pyright: ignore[reportUnusedFunction]
        return hand_service.personas(data_dir)

    @app.post("/api/hand")
    def hand(request: HandRequest) -> HandResponse:  # pyright: ignore[reportUnusedFunction]
        """Replay the hand from the request, run bots to the human's turn, return the table."""
        try:
            return hand_service.play(request, data_dir)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/report", status_code=201)
    def report(body: ReportIn, request: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Save a tester's bug report or comment."""
        stored = Report(
            **body.model_dump(),
            id=uuid.uuid4().hex[:12],
            receivedAt=datetime.now(UTC),
            userAgent=(request.headers.get("user-agent") or "")[:300] or None,
            version=__version__,
        )
        # Always log it too: on hosts without a persistent disk the log is the durable copy.
        log.warning("tester report %s", stored.model_dump_json())
        try:
            reports.add(stored)
        except Exception:  # a storage outage must not lose the tester's submission
            log.exception("could not store report %s", stored.id)
        return {"id": stored.id}

    @app.get("/")
    def index() -> FileResponse:  # pyright: ignore[reportUnusedFunction]
        page = frontend_dir / "index.html"
        if not page.exists():
            raise HTTPException(status_code=404, detail="frontend/index.html is missing")
        # The page changes with every release; never let a browser reuse an old copy.
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
