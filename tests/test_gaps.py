"""Tests for the gap finder, written before the gap finder itself.

A meeting is a gap when it happened at least 3 days ago and no follow-up
email was sent for it.
"""

from datetime import date

from followup_agent.data import load_meetings, load_sent_emails
from followup_agent.gaps import find_gaps
from followup_agent.models import Meeting, SentEmail

TODAY = date(2026, 12, 8)


def meeting(id: str, on: str, notes: str = "Some notes.") -> Meeting:
    return Meeting(
        id=id,
        contact="Test Contact",
        email="test@example.com",
        company="Test Co",
        date=date.fromisoformat(on),
        owner="Test Owner",
        notes=notes,
    )


def sent(meeting_id: str, on: str) -> SentEmail:
    return SentEmail(
        id=f"e-{meeting_id}",
        meeting_id=meeting_id,
        to="test@example.com",
        subject="Following up",
        sent_at=date.fromisoformat(on),
    )


def ids(meetings: list[Meeting]) -> list[str]:
    return [m.id for m in meetings]


# --- Edge cases from the plan ---------------------------------------------


def test_meeting_already_followed_up_is_not_flagged():
    meetings = [meeting("a", "2026-11-23")]
    emails = [sent("a", "2026-11-24")]
    assert find_gaps(meetings, emails, today=TODAY) == []


def test_meeting_followed_up_after_two_days_is_not_flagged():
    meetings = [meeting("a", "2026-11-24")]
    emails = [sent("a", "2026-11-26")]
    assert find_gaps(meetings, emails, today=TODAY) == []


def test_meeting_from_today_is_not_due_yet():
    meetings = [meeting("a", "2026-12-08")]
    assert find_gaps(meetings, [], today=TODAY) == []


def test_meeting_with_empty_notes_is_still_flagged():
    meetings = [meeting("a", "2026-12-01", notes="")]
    assert ids(find_gaps(meetings, [], today=TODAY)) == ["a"]


def test_meeting_with_spanish_notes_is_flagged():
    meetings = [meeting("a", "2026-12-02", notes="Pidió una propuesta en español.")]
    assert ids(find_gaps(meetings, [], today=TODAY)) == ["a"]


# --- The 3-day boundary ----------------------------------------------------


def test_meeting_exactly_three_days_ago_is_flagged():
    meetings = [meeting("a", "2026-12-05")]
    assert ids(find_gaps(meetings, [], today=TODAY)) == ["a"]


def test_meeting_two_days_ago_is_not_flagged():
    meetings = [meeting("a", "2026-12-06")]
    assert find_gaps(meetings, [], today=TODAY) == []


def test_future_meeting_is_not_flagged():
    meetings = [meeting("a", "2026-12-09")]
    assert find_gaps(meetings, [], today=TODAY) == []


def test_days_threshold_can_be_changed():
    meetings = [meeting("a", "2026-12-06")]
    assert ids(find_gaps(meetings, [], today=TODAY, days=2)) == ["a"]


# --- Matching emails to meetings -------------------------------------------


def test_email_for_another_meeting_does_not_count():
    """Same contact, two meetings: only the first was followed up."""
    meetings = [meeting("first", "2026-11-10"), meeting("second", "2026-12-03")]
    emails = [sent("first", "2026-11-11")]
    assert ids(find_gaps(meetings, emails, today=TODAY)) == ["second"]


def test_late_follow_up_still_counts_as_followed_up():
    meetings = [meeting("a", "2026-11-30")]
    emails = [sent("a", "2026-12-04")]
    assert find_gaps(meetings, emails, today=TODAY) == []


def test_gaps_are_returned_oldest_first():
    meetings = [
        meeting("newer", "2026-12-04"),
        meeting("oldest", "2026-11-18"),
        meeting("middle", "2026-12-01"),
    ]
    assert ids(find_gaps(meetings, [], today=TODAY)) == ["oldest", "middle", "newer"]


def test_no_meetings_returns_empty_list():
    assert find_gaps([], [], today=TODAY) == []


# --- The real sample data --------------------------------------------------


def test_sample_data_flags_the_expected_meetings():
    gaps = find_gaps(load_meetings(), load_sent_emails(), today=TODAY)
    assert sorted(ids(gaps)) == ["m04", "m05", "m06", "m10", "m11", "m13", "m14", "m18"]


def test_sample_data_never_flags_a_followed_up_meeting():
    emails = load_sent_emails()
    followed_up = {e.meeting_id for e in emails}
    gaps = find_gaps(load_meetings(), emails, today=TODAY)
    assert followed_up.isdisjoint(ids(gaps))
