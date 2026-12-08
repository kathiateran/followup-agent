"""The approval step: no draft is ready to send until a person says so.

Every draft starts as `pending`. A reviewer approves it, edits it, or
rejects it with a note. Only approved and edited drafts are written to the
ready-to-send file, and neither can still contain a [placeholder]. Decisions are final: a reviewed draft can't be reviewed
again, so a rejected draft can never slip into the ready-to-send list.
"""

import json
import re
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field

from followup_agent.drafting import Draft, DraftResult


class Status(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EDITED = "edited"
    REJECTED = "rejected"


READY_STATUSES = {Status.APPROVED, Status.EDITED}


class ReviewError(ValueError):
    """Raised when a review action breaks the rules."""


class DraftRecord(BaseModel):
    """One drafted follow-up and what the reviewer decided about it."""

    meeting_id: str
    contact: str
    email: str
    company: str
    meeting_date: date
    owner: str
    notes: str
    draft: Draft  # exactly what Claude wrote, never changed
    status: Status = Status.PENDING
    final: Draft | None = None  # the reviewer's version, for edited drafts
    reject_note: str | None = None
    reviewed_at: datetime | None = None
    model: str = ""
    attempts: int = 1
    input_tokens: int = 0
    output_tokens: int = 0

    @classmethod
    def from_result(cls, result: DraftResult, model: str) -> "DraftRecord":
        if result.draft is None:
            raise ReviewError("a failed draft can't be queued for review")
        m = result.meeting
        return cls(
            meeting_id=m.id, contact=m.contact, email=m.email, company=m.company,
            meeting_date=m.date, owner=m.owner, notes=m.notes, draft=result.draft,
            model=model, attempts=result.attempts,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens,
        )

    @property
    def to_send(self) -> Draft | None:
        """The version that would be sent, or None if it isn't ready."""
        if self.status == Status.APPROVED:
            return self.draft
        if self.status == Status.EDITED:
            return self.final
        return None


# --- Review actions ----------------------------------------------------------


def _require_pending(record: DraftRecord) -> None:
    if record.status != Status.PENDING:
        raise ReviewError(f"{record.meeting_id} was already {record.status}; decisions are final")


def _now() -> datetime:
    return datetime.now(timezone.utc)


PLACEHOLDER = re.compile(r"\[[^\[\]\n]+\]")


def find_placeholders(draft: Draft) -> list[str]:
    """Square-bracket placeholders Claude left for the salesperson to fill in."""
    return PLACEHOLDER.findall(f"{draft.subject}\n{draft.body}")


def _require_no_placeholders(draft: Draft) -> None:
    found = find_placeholders(draft)
    if found:
        raise ReviewError(f"fill in the placeholders first: {', '.join(found)}")


def approve(record: DraftRecord) -> DraftRecord:
    _require_pending(record)
    _require_no_placeholders(record.draft)
    return record.model_copy(update={"status": Status.APPROVED, "reviewed_at": _now()})


def edit(record: DraftRecord, **changes: str) -> DraftRecord:
    """Save the reviewer's version. Pass any of subject, body, next_step."""
    _require_pending(record)
    unknown = set(changes) - {"subject", "body", "next_step"}
    if unknown:
        raise ReviewError(f"can't edit {', '.join(sorted(unknown))}")
    final = Draft.model_validate({**record.draft.model_dump(), **changes})
    if final == record.draft:
        raise ReviewError("nothing changed; approve it instead")
    _require_no_placeholders(final)
    return record.model_copy(
        update={"status": Status.EDITED, "final": final, "reviewed_at": _now()}
    )


def reject(record: DraftRecord, note: str) -> DraftRecord:
    _require_pending(record)
    if not note or not note.strip():
        raise ReviewError("a rejection needs a note saying why")
    return record.model_copy(
        update={"status": Status.REJECTED, "reject_note": note.strip(), "reviewed_at": _now()}
    )


def ready_to_send(records: list[DraftRecord]) -> list[dict]:
    """The emails a person has signed off on, and nothing else."""
    ready = []
    for r in records:
        email = r.to_send
        if r.status in READY_STATUSES and email is not None:
            ready.append({
                "meeting_id": r.meeting_id,
                "to": r.email,
                "subject": email.subject,
                "body": email.body,
                "status": r.status.value,
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            })
    return ready


# --- Storage -----------------------------------------------------------------


class Store:
    """Drafts live in one JSON file; ready-to-send is rewritten on every save."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.drafts_path = folder / "drafts.json"
        self.ready_path = folder / "ready_to_send.json"

    def load(self) -> list[DraftRecord]:
        if not self.drafts_path.exists():
            return []
        data = json.loads(self.drafts_path.read_text(encoding="utf-8"))
        if isinstance(data, list):  # file from before the approval step
            legacy = self.drafts_path.with_name("drafts-before-review.json")
            self.drafts_path.replace(legacy)
            print(f"Moved an older drafts file to {legacy.name}; starting a new queue.")
            return []
        return [DraftRecord.model_validate(r) for r in data["drafts"]]

    def save(self, records: list[DraftRecord]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        _write_json(self.drafts_path, {"drafts": [r.model_dump(mode="json") for r in records]})
        _write_json(self.ready_path, ready_to_send(records))


def _write_json(path: Path, data) -> None:
    # Write to a temp file, then swap it in, so a crash never leaves half a file.
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def counts(records: list[DraftRecord]) -> dict[str, int]:
    return {s.value: sum(r.status == s for r in records) for s in Status}
