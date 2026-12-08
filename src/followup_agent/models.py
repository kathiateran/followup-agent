"""Data shapes for meetings and the follow-up emails already sent."""

from datetime import date

from pydantic import BaseModel


class Meeting(BaseModel):
    id: str
    contact: str
    email: str
    company: str
    date: date
    owner: str
    notes: str = ""


class SentEmail(BaseModel):
    id: str
    meeting_id: str
    to: str
    subject: str
    sent_at: date
