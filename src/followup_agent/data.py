"""Load the sample data from data/ and validate it with Pydantic."""

from pathlib import Path

from pydantic import TypeAdapter

from followup_agent.models import Meeting, SentEmail

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_meetings(path: Path = DATA_DIR / "meetings.json") -> list[Meeting]:
    return TypeAdapter(list[Meeting]).validate_json(path.read_text(encoding="utf-8"))


def load_sent_emails(path: Path = DATA_DIR / "sent_emails.json") -> list[SentEmail]:
    return TypeAdapter(list[SentEmail]).validate_json(path.read_text(encoding="utf-8"))
