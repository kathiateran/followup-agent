"""Find meetings that never got a follow-up email.

This is plain Python with no model calls, so it is fast, free and fully
testable. Only the meetings it returns are sent to Claude for drafting.
"""

from datetime import date

from followup_agent.models import Meeting, SentEmail

DEFAULT_DAYS = 3


def find_gaps(
    meetings: list[Meeting],
    sent_emails: list[SentEmail],
    today: date,
    days: int = DEFAULT_DAYS,
) -> list[Meeting]:
    """Return meetings at least `days` old with no follow-up, oldest first.

    A follow-up counts when an email was sent for that meeting's id, however
    late. Emails for a different meeting with the same contact don't count.
    """
    followed_up = {email.meeting_id for email in sent_emails}
    gaps = [
        m
        for m in meetings
        if m.id not in followed_up and (today - m.date).days >= days
    ]
    return sorted(gaps, key=lambda m: m.date)
