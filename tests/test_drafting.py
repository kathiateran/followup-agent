"""Drafting tests. They use a fake model, so they never call the API and cost nothing."""

import json
from datetime import date

from followup_agent.drafting import DRAFT_SCHEMA, Draft, ModelReply, build_prompts, draft_followup
from followup_agent.models import Meeting

TODAY = date(2026, 12, 8)

GOOD = json.dumps({
    "subject": "Room booking for Atlas Coworking",
    "body": "Hi Grace, thanks for walking me through the double-booking problem...",
    "next_step": "Send annual billing options",
    "missing_info": ["annual discount"],
})


class FakeModel:
    """Returns the replies it was given, in order, and records each prompt."""

    def __init__(self, *replies: str | ModelReply):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def generate(self, system: str, user: str) -> ModelReply:
        self.prompts.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, ModelReply):
            return reply
        return ModelReply(text=reply, input_tokens=100, output_tokens=50)


CUT_OFF = ModelReply(text="", input_tokens=100, output_tokens=2048, stop_reason="max_tokens")


def meeting(notes: str = "Wants room booking with member logins.") -> Meeting:
    return Meeting(
        id="m06", contact="Grace Liu", email="grace@atlascowork.example",
        company="Atlas Coworking", date=date(2026, 12, 5), owner="Ava Chen", notes=notes,
    )


def test_valid_reply_becomes_a_draft_on_the_first_try():
    result = draft_followup(meeting(), today=TODAY, model=FakeModel(GOOD))
    assert result.ok
    assert result.attempts == 1
    assert result.draft.next_step == "Send annual billing options"


def test_invalid_json_is_retried_once_and_then_succeeds():
    model = FakeModel("this is not json", GOOD)
    result = draft_followup(meeting(), model, today=TODAY)
    assert result.ok
    assert result.attempts == 2
    assert "not valid" in model.prompts[1]  # the error was sent back to the model


def test_two_bad_replies_give_an_error_not_a_draft():
    result = draft_followup(meeting(), today=TODAY, model=FakeModel("nope", "still nope"))
    assert not result.ok
    assert result.draft is None
    assert result.attempts == 2
    assert result.error


def test_empty_next_step_is_rejected():
    bad = json.dumps({"subject": "Hi", "body": "Hello", "next_step": "  ", "missing_info": []})
    result = draft_followup(meeting(), today=TODAY, model=FakeModel(bad, bad))
    assert not result.ok
    assert "next_step" in result.error


def test_missing_field_is_rejected():
    bad = json.dumps({"subject": "Hi", "body": "Hello"})
    result = draft_followup(meeting(), today=TODAY, model=FakeModel(bad, GOOD))
    assert result.attempts == 2
    assert result.ok


def test_tokens_add_up_across_attempts():
    result = draft_followup(meeting(), today=TODAY, model=FakeModel("nope", GOOD))
    assert (result.input_tokens, result.output_tokens) == (200, 100)


def test_empty_notes_are_marked_in_the_prompt():
    _, user = build_prompts(meeting(notes=""), TODAY)
    assert "(no notes were taken)" in user


def test_notes_with_dollar_signs_and_braces_are_kept_as_written():
    _, user = build_prompts(meeting(notes="Budget is $500 {approx}."), TODAY)
    assert "Budget is $500 {approx}." in user


def test_schema_matches_the_draft_model():
    assert set(DRAFT_SCHEMA["properties"]) == set(Draft.model_fields)
    assert set(DRAFT_SCHEMA["required"]) == set(Draft.model_fields)


def test_prompt_tells_the_model_today_and_how_long_ago_the_meeting_was():
    _, user = build_prompts(meeting(), TODAY)
    assert "Today's date: 2026-12-08 (Tuesday)" in user
    assert "2026-12-05 (Saturday) (3 days ago)" in user


def test_system_prompt_includes_the_relay_product_facts():
    system, _ = build_prompts(meeting(), TODAY)
    assert "<relay_facts>" in system
    assert "Single sign-on (SSO): not available" in system
    assert "$" not in system  # every template placeholder was filled


def test_reply_cut_off_at_the_token_limit_is_retried():
    result = draft_followup(meeting(), today=TODAY, model=FakeModel(CUT_OFF, GOOD))
    assert result.ok
    assert result.attempts == 2


def test_two_cut_off_replies_report_the_token_limit_not_bad_json():
    result = draft_followup(meeting(), today=TODAY, model=FakeModel(CUT_OFF, CUT_OFF))
    assert not result.ok
    assert "token limit" in result.error
    assert result.output_tokens == 4096
