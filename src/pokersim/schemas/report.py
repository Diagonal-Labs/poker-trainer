"""A tester's bug report or comment, as submitted and as stored."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CONTEXT_BYTES = 20_000


class ReportIn(BaseModel):
    """What the page sends. `context` is the table state (seed, seats, actions...) that lets the
    hand be replayed, since the engine is deterministic for a given seed and action list."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["bug", "comment"] = "bug"
    message: str = Field(min_length=1, max_length=2000)
    contact: str | None = Field(default=None, max_length=200)  # optional, so we can reply
    context: dict[str, Any] = {}

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value.strip()

    @field_validator("context")
    @classmethod
    def _small(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value)) > MAX_CONTEXT_BYTES:
            raise ValueError("context is too large")
        return value


class Report(ReportIn):
    """A report as stored: the submission plus what the server knows."""

    id: str
    receivedAt: datetime
    userAgent: str | None = None
    version: str
