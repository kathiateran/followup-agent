"""Terminal review tests, with scripted answers instead of a keyboard."""

from datetime import date

from followup_agent.drafting import Draft, DraftResult
from followup_agent.models import Meeting
from followup_agent.review import DraftRecord, Status, ready_to_send
from followup_agent.terminal import from_edit_text, review_pending, to_edit_text


def record(meeting_id: str, body: str = "Hi Grace, thanks for the meeting.") -> DraftRecord:
    meeting = Meeting(id=meeting_id, contact="Grace Liu", email="grace@atlascowork.example",
                      company="Atlas Coworking", date=date(2026, 12, 5), owner="Ava Chen",
                      notes="Wants room booking.")
    draft = Draft(subject="Room booking", body=body, next_step="Ask for times")
    return DraftRecord.from_result(DraftResult(meeting, draft, 1, 100, 50), model="fake")


class Session:
    def __init__(self, *answers: str, edited_text: str = ""):
        self.answers = list(answers)
        self.edited_text = edited_text
        self.saves = 0
        self.output: list[str] = []

    def ask(self, prompt: str) -> str:
        return self.answers.pop(0)

    def save(self, records) -> None:
        self.saves += 1

    def editor(self, text: str) -> str:
        return self.edited_text

    def run(self, records):
        return review_pending(records, save=self.save, ask=self.ask,
                              editor=self.editor, out=self.output.append)


def test_approve_reject_and_skip_in_one_session():
    s = Session("a", "r", "Wrong tone", "s")
    result = s.run([record("a"), record("b"), record("c")])
    assert [r.status for r in result] == [Status.APPROVED, Status.REJECTED, Status.PENDING]
    assert result[1].reject_note == "Wrong tone"
    assert s.saves == 2  # saved after each decision, not after the skip


def test_quitting_keeps_earlier_decisions():
    s = Session("a", "q")
    result = s.run([record("a"), record("b")])
    assert [r.status for r in result] == [Status.APPROVED, Status.PENDING]


def test_reject_without_a_note_asks_again():
    s = Session("r", "", "r", "Inaccurate claim")
    result = s.run([record("a")])
    assert result[0].status == Status.REJECTED
    assert any("needs a note" in line for line in s.output)


def test_approving_a_draft_with_placeholders_is_refused_then_edited():
    text = "Subject: Room booking\nNext step: Ask for times\n---\nPricing is $12 per login."
    s = Session("a", "e", edited_text=text)
    result = s.run([record("a", body="Pricing is [price] per login.")])
    assert result[0].status == Status.EDITED
    assert ready_to_send(result)[0]["body"] == "Pricing is $12 per login."
    assert any("fill in the placeholders" in line for line in s.output)


def test_edit_text_round_trip():
    r = record("a", body="Line one.\n\nLine two.")
    fields = from_edit_text(to_edit_text(r))
    assert fields == {"subject": "Room booking", "next_step": "Ask for times",
                      "body": "Line one.\n\nLine two."}


def test_nothing_pending():
    s = Session()
    s.run([])
    assert "No pending drafts" in s.output[0]
