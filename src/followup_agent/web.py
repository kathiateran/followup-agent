"""The review screen: one FastAPI app serving one HTML page and a small JSON API.

    uv run followup-agent serve

Every action goes through the same rules as the terminal review (review.py),
so the screen can't approve anything the rules wouldn't.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from followup_agent.review import (
    DraftRecord, ReviewError, Store, approve, counts, edit, find_placeholders,
    ready_to_send, reject,
)

PAGE = Path(__file__).resolve().parent / "static" / "review.html"


class EditRequest(BaseModel):
    subject: str
    body: str
    next_step: str


class RejectRequest(BaseModel):
    note: str


def _view(record: DraftRecord) -> dict:
    data = record.model_dump(mode="json")
    data["placeholders"] = find_placeholders(record.draft)
    data["word_count"] = len((record.to_send or record.draft).body.split())
    return data


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="Follow-up review")

    def snapshot() -> dict:
        records = store.load()
        return {
            "drafts": [_view(r) for r in records],
            "counts": counts(records),
            "ready": len(ready_to_send(records)),
        }

    def act(meeting_id: str, action) -> dict:
        records = store.load()
        for i, r in enumerate(records):
            if r.meeting_id == meeting_id:
                try:
                    records[i] = action(r)
                except ReviewError as e:
                    raise HTTPException(status_code=409, detail=str(e))
                except ValueError as e:
                    raise HTTPException(status_code=422, detail=str(e))
                store.save(records)
                return snapshot()
        raise HTTPException(status_code=404, detail=f"No draft for meeting {meeting_id}")

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(PAGE)

    @app.get("/api/drafts")
    def list_drafts() -> dict:
        return snapshot()

    @app.post("/api/drafts/{meeting_id}/approve")
    def approve_draft(meeting_id: str) -> dict:
        return act(meeting_id, approve)

    @app.post("/api/drafts/{meeting_id}/edit")
    def edit_draft(meeting_id: str, req: EditRequest) -> dict:
        return act(meeting_id, lambda r: edit(r, **req.model_dump()))

    @app.post("/api/drafts/{meeting_id}/reject")
    def reject_draft(meeting_id: str, req: RejectRequest) -> dict:
        return act(meeting_id, lambda r: reject(r, req.note))

    return app
