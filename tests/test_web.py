"""Review screen API tests: the screen follows the same rules as the terminal."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from followup_agent.drafting import Draft, DraftResult
from followup_agent.models import Meeting
from followup_agent.review import DraftRecord, Store
from followup_agent.web import create_app


def record(meeting_id: str, body: str) -> DraftRecord:
    meeting = Meeting(id=meeting_id, contact="Grace Liu", email="grace@atlascowork.example",
                      company="Atlas Coworking", date=date(2026, 12, 5), owner="Ava Chen",
                      notes="Wants room booking.")
    draft = Draft(subject="Room booking", body=body, next_step="Ask for times")
    return DraftRecord.from_result(DraftResult(meeting, draft, 1, 100, 50), model="fake")


@pytest.fixture
def client(tmp_path):
    store = Store(tmp_path)
    store.save([
        record("clean", "Hi Grace, thanks for the meeting."),
        record("blank", "Pricing is [price per login]."),
    ])
    return TestClient(create_app(store)), store


def test_page_loads(client):
    c, _ = client
    res = c.get("/")
    assert res.status_code == 200
    assert "Follow-up review" in res.text


def test_list_shows_placeholders_and_counts(client):
    c, _ = client
    data = c.get("/api/drafts").json()
    by_id = {d["meeting_id"]: d for d in data["drafts"]}
    assert by_id["blank"]["placeholders"] == ["[price per login]"]
    assert data["counts"]["pending"] == 2
    assert data["ready"] == 0


def test_approve_saves_and_updates_ready_count(client):
    c, store = client
    data = c.post("/api/drafts/clean/approve").json()
    assert data["ready"] == 1
    assert store.load()[0].status == "approved"


def test_approve_with_placeholder_is_refused(client):
    c, _ = client
    res = c.post("/api/drafts/blank/approve")
    assert res.status_code == 409
    assert "placeholders" in res.json()["detail"]


def test_edit_that_fills_the_placeholder_is_ready(client):
    c, _ = client
    res = c.post("/api/drafts/blank/edit",
                 json={"subject": "Room booking", "body": "Pricing is $12 per login.",
                       "next_step": "Ask for times"})
    assert res.status_code == 200
    assert res.json()["ready"] == 1


def test_reject_needs_a_note(client):
    c, _ = client
    assert c.post("/api/drafts/clean/reject", json={"note": " "}).status_code == 409


def test_rejected_draft_cannot_be_approved_through_the_screen(client):
    c, store = client
    c.post("/api/drafts/clean/reject", json={"note": "Wrong claim"})
    res = c.post("/api/drafts/clean/approve")
    assert res.status_code == 409
    assert c.get("/api/drafts").json()["ready"] == 0


def test_empty_body_in_an_edit_is_rejected(client):
    c, _ = client
    res = c.post("/api/drafts/clean/edit",
                 json={"subject": "Room booking", "body": "  ", "next_step": "Ask for times"})
    assert res.status_code == 422


def test_unknown_draft_is_404(client):
    c, _ = client
    assert c.post("/api/drafts/nope/approve").status_code == 404
