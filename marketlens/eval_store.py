"""Local evaluation records scoped to an immutable briefing, separate from report exports."""

import json
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import ConfigDict, Field, field_validator

from .models import Briefing, Record
from .providers import ModelRoute

DEFAULT_PATH = Path(__file__).resolve().parents[1] / ".marketlens" / "evaluations.sqlite3"
ISSUE_TYPES = (
    "Wrong or missing competitor",
    "Pricing error",
    "Feature error",
    "Unclear positioning",
    "Stale or missing news",
    "Missing or weak citation",
    "Unclear next step",
    "Other",
)
_PRIVATE = re.compile(
    r"\b(?:sk-|tvly-|gh[pousr]_|AKIA)[\w-]{8,}|\bbearer\s+[\w.-]{8,}|"
    r"\b(?:api[_ -]?key|access[_ -]?token|secret|password)\s*[=:]\s*\S+|"
    r"\b[0-9a-f]{32,}\b|[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b|\x00",
    re.I,
)


class Feedback(Record):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True, revalidate_instances="always")
    usefulness: int | None = Field(default=None, ge=1, le=5)
    decision: Literal["Yes", "Partly", "No"]
    issues: list[str] = Field(default_factory=list, max_length=len(ISSUE_TYPES))
    comment: str = Field(default="", max_length=1000)

    @field_validator("issues")
    @classmethod
    def check_issues(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)) or not set(values).issubset(ISSUE_TYPES):
            raise ValueError("Select each issue from the available options at most once.")
        return values

    @field_validator("comment")
    @classmethod
    def public_comment(cls, value: str) -> str:
        if _PRIVATE.search(value):
            raise ValueError("Please remove email addresses and credentials from your comment.")
        return value


class StoreError(Exception):
    """A display-safe local storage error."""


def briefing_id(brief: Briefing) -> str:
    """Fingerprint all exported fields, preserving list order and ignoring mapping order."""
    canonical = json.dumps(brief.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def _metadata(brief: Briefing) -> dict[str, Any]:
    usage = brief.usage
    simulated = bool(usage and usage.simulated)
    if brief.mode == "sample":
        origin = "sample"
    elif simulated:
        origin = "replay"
    else:
        # The saved Tavily snapshot predates per-run usage.
        origin = "live" if usage else "archive"
    metrics = usage and usage.metrics
    provider = metrics and metrics.policy.search_provider
    return {
        "company": brief.request.company,
        "mode": brief.mode,
        "origin": origin,
        "as_of": brief.as_of.isoformat(),
        "search_provider": (provider or "tavily") if origin in ("live", "archive") else None,
        "simulated": simulated,
        "partial": bool(usage and usage.partial),
    }


def _reviewer(report: str, reviewer: str) -> str:
    if not reviewer.strip():
        raise StoreError("Feedback requires a review session.")
    # Keep session identifiers out of storage and avoid linking reviewers across reports.
    return sha256((report + reviewer).encode()).hexdigest()


def _judge(route: ModelRoute, rubric_version: str) -> str:
    return json.dumps([route.provider, route.model, rubric_version])


def _object(value: str) -> dict[str, Any]:
    data = json.loads(value)
    if not isinstance(data, dict):
        raise ValueError("Expected an evaluation record.")
    return data


class EvalStore:
    def __init__(self, path: Path | None = None):
        self.path = path or DEFAULT_PATH

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            if self.path.is_symlink():
                raise StoreError("Choose a local evaluation database file.")
            if write:
                self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                self.path.touch(mode=0o600, exist_ok=True)
            exists = write or self.path.exists()
            if exists and os.name == "posix" and self.path.stat().st_mode & 0o077:
                raise StoreError("Restrict the evaluation database to the current user.")
            # Before the first save, reads use an empty schema without creating files.
            uri = self.path.absolute().as_uri() + ("?mode=rw" if write else "?mode=ro")
            with closing(sqlite3.connect(uri if exists else ":memory:", uri=True, timeout=3)) as db, db:
                if write or not exists:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute(
                        """CREATE TABLE IF NOT EXISTS evaluations (
                            briefing_id TEXT NOT NULL, kind TEXT NOT NULL, identity TEXT NOT NULL,
                            metadata TEXT NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL,
                            PRIMARY KEY (briefing_id, kind, identity)
                        )"""
                    )
                yield db
        except (sqlite3.Error, OSError, ValueError, TypeError):
            raise StoreError(
                "Could not access the local evaluation database. Check its permissions and format."
            ) from None

    def prepare(self) -> None:
        """Check write access before starting a billable evaluation."""
        with self._connect(write=True) as db:
            db.execute(
                "SELECT briefing_id, kind, identity, metadata, payload, updated_at FROM evaluations LIMIT 0"
            )

    def _get(self, report: str, kind: str, identity: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT payload FROM evaluations WHERE briefing_id=? AND kind=? AND identity=?",
                (report, kind, identity),
            ).fetchone()
            return _object(row[0]) if row else None

    def _save(self, brief: Briefing, kind: str, identity: str, payload: dict[str, Any]) -> dict[str, Any]:
        key = (briefing_id(brief), kind, identity)
        with self._connect(write=True) as db:
            db.execute(
                """INSERT INTO evaluations (briefing_id, kind, identity, metadata, payload, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (briefing_id, kind, identity) DO UPDATE SET
                   payload=excluded.payload, updated_at=excluded.updated_at WHERE excluded.kind='feedback'""",
                (
                    *key,
                    json.dumps(_metadata(brief)),
                    json.dumps(payload, allow_nan=False),
                    datetime.now(UTC).isoformat(),
                ),
            )
            # A concurrent judge can win the insert. Return the durable result in either case.
            row = db.execute(
                "SELECT payload FROM evaluations WHERE briefing_id=? AND kind=? AND identity=?", key
            ).fetchone()
            return _object(row[0])

    def get_feedback(self, brief: Briefing, reviewer: str) -> Feedback | None:
        report = briefing_id(brief)
        payload = self._get(report, "feedback", _reviewer(report, reviewer))
        if payload is None:
            return None
        try:
            return Feedback.model_validate(payload)
        except ValueError as exc:
            raise StoreError("The saved feedback has an invalid format.") from exc

    def save_feedback(self, brief: Briefing, reviewer: str, feedback: Feedback) -> None:
        identity = _reviewer(briefing_id(brief), reviewer)
        self._save(brief, "feedback", identity, Feedback.model_validate(feedback).model_dump(mode="json"))

    def get_judge(self, brief: Briefing, route: ModelRoute, rubric_version: str) -> dict[str, Any] | None:
        return self._get(briefing_id(brief), "judge", _judge(route, rubric_version))

    def save_judge(
        self, brief: Briefing, route: ModelRoute, rubric_version: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return self._save(brief, "judge", _judge(route, rubric_version), payload)

    def records(self) -> list[dict[str, Any]]:
        """Read local records in chronological order for owner analysis. Never export identities."""
        with self._connect() as db:
            rows = db.execute(
                """SELECT briefing_id, kind, metadata, payload, updated_at
                   FROM evaluations ORDER BY updated_at, rowid"""
            )
            return [
                {
                    **_object(metadata),
                    "briefing_id": report,
                    "kind": kind,
                    "payload": _object(payload),
                    "updated_at": updated,
                }
                for report, kind, metadata, payload, updated in rows
            ]
