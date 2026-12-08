"""Approval step tests: nothing is ready to send without a person's sign-off."""

import json
from datetime import date

import pytest

from followup_agent.drafting import Draft, DraftResult
from followup_agent.models import Meeting
from followup_agent.review import (
    DraftRecord, ReviewError, Status, Store, approve, counts, edit, ready_to_send, reject,
)

DRAFT = Draft(
    subject="Room booking for Atlas Coworking",
    body="Hi Grace, thanks for walking me through the double-booking problem.",
    next_step="Ask Grace for call times",
    missing_info=["annual discount"],
)


def record(meeting_id: str = "m06") -> DraftRecord:
    meeting = Meeting(
        id=meeting_id, contact="Grace Liu", email="grace@atlascowork.example",
        company="Atlas Coworking", date=date(2026, 12, 5), owner="Ava Chen", notes="Notes.",
    )
    result = DraftResult(meeting, DRAFT, attempts=1, input_tokens=100, output_tokens=50)
    return DraftRecord.from_result(result, model="fake")


# --- Starting state --------------------------------------------------------


def test_new_drafts_start_as_pending():
    assert record().status == Status.PENDING


def test_pending_drafts_are_not_ready_to_send():
    assert ready_to_send([record()]) == []


def test_a_failed_draft_cannot_be_queued():
    meeting = Meeting(id="x", contact="A", email="a@example.com", company="C",
                      date=date(2026, 12, 1), owner="O")
    result = DraftResult(meeting, None, attempts=2, input_tokens=0, output_tokens=0, error="bad")
    with pytest.raises(ReviewError):
        DraftRecord.from_result(result, model="fake")


# --- Approve ----------------------------------------------------------------


def test_approved_draft_is_ready_to_send_as_written():
    ready = ready_to_send([approve(record())])
    assert len(ready) == 1
    assert ready[0]["subject"] == DRAFT.subject
    assert ready[0]["to"] == "grace@atlascowork.example"
    assert ready[0]["status"] == "approved"


# --- Edit -------------------------------------------------------------------


def test_edited_draft_sends_the_edited_version():
    edited = edit(record(), body="Hi Grace, here's the pricing you asked for.")
    assert edited.status == Status.EDITED
    assert ready_to_send([edited])[0]["body"] == "Hi Grace, here's the pricing you asked for."


def test_editing_keeps_what_claude_originally_wrote():
    edited = edit(record(), subject="New subject")
    assert edited.draft == DRAFT
    assert edited.final.subject == "New subject"


def test_edit_with_no_changes_is_refused():
    with pytest.raises(ReviewError, match="nothing changed"):
        edit(record(), subject=DRAFT.subject)


def test_edit_cannot_empty_the_body():
    with pytest.raises(ValueError):
        edit(record(), body="   ")


def test_edit_only_allows_email_fields():
    with pytest.raises(ReviewError):
        edit(record(), status="approved")


# --- Reject -----------------------------------------------------------------


def test_rejected_draft_is_never_ready_to_send():
    rejected = reject(record(), note="Wrong product claim")
    assert rejected.status == Status.REJECTED
    assert rejected.reject_note == "Wrong product claim"
    assert ready_to_send([rejected]) == []


def test_rejection_needs_a_note():
    with pytest.raises(ReviewError, match="note"):
        reject(record(), note="  ")


# --- Decisions are final ----------------------------------------------------


@pytest.mark.parametrize("decide", [
    lambda r: approve(r),
    lambda r: edit(r, subject="Changed"),
    lambda r: reject(r, note="No"),
])
def test_a_rejected_draft_can_never_be_approved_or_edited(decide):
    rejected = reject(record(), note="Not accurate")
    with pytest.raises(ReviewError, match="already rejected"):
        decide(rejected)


def test_an_approved_draft_cannot_be_rejected_later():
    with pytest.raises(ReviewError):
        reject(approve(record()), note="Changed my mind")


def test_ready_to_send_only_includes_signed_off_drafts():
    records = [
        approve(record("a")),
        edit(record("b"), subject="Edited"),
        reject(record("c"), note="No"),
        record("d"),  # still pending
    ]
    assert [r["meeting_id"] for r in ready_to_send(records)] == ["a", "b"]
    assert counts(records) == {"pending": 1, "approved": 1, "edited": 1, "rejected": 1}


# --- Storage ----------------------------------------------------------------


def test_store_round_trip_and_ready_file(tmp_path):
    store = Store(tmp_path)
    records = [approve(record("a")), reject(record("b"), note="No"), record("c")]
    store.save(records)

    assert store.load() == records
    ready = json.loads(store.ready_path.read_text())
    assert [r["meeting_id"] for r in ready] == ["a"]


def test_store_starts_empty(tmp_path):
    assert Store(tmp_path).load() == []


def test_store_moves_aside_an_old_style_drafts_file(tmp_path):
    (tmp_path / "drafts.json").write_text("[]")
    assert Store(tmp_path).load() == []
    assert (tmp_path / "drafts-before-review.json").exists()


# --- Placeholders -------------------------------------------------------------


def with_body(body: str) -> DraftRecord:
    r = record()
    return r.model_copy(update={"draft": r.draft.model_copy(update={"body": body})})


def test_draft_with_a_placeholder_cannot_be_approved():
    with pytest.raises(ReviewError, match=r"\[price per login\]"):
        approve(with_body("Pricing is [price per login] per month."))


def test_edit_that_leaves_a_placeholder_is_refused():
    r = with_body("Pricing is [price per login] per month.")
    with pytest.raises(ReviewError, match="placeholders"):
        edit(r, subject="Pricing for Atlas")


def test_filling_the_placeholder_in_an_edit_makes_it_ready():
    r = with_body("Pricing is [price per login] per month.")
    edited = edit(r, body="Pricing is $12 per login per month.")
    assert ready_to_send([edited])[0]["body"] == "Pricing is $12 per login per month."
