"""Draft a follow-up email for one meeting with Claude.

The model is hidden behind a small `Model` interface, so tests can swap in a
fake model that returns whatever text they want and costs nothing.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from string import Template
from typing import Protocol

import anthropic
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from followup_agent.models import Meeting

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
DEFAULT_MODEL = "claude-haiku-5-5"
# Haiku 5.5 thinks before answering, and thinking tokens count toward
# max_tokens. 1024 was too tight: some replies spent it all on thinking and
# came back empty. Low effort keeps thinking short; 2048 leaves headroom.
DEFAULT_MAX_TOKENS = 2048
DEFAULT_EFFORT = "low"


class Draft(BaseModel):
    """What we need back from Claude for every flagged meeting."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1)
    next_step: str = Field(min_length=1)
    missing_info: list[str] = Field(default_factory=list)


# The JSON shape Claude is asked to return. Structured output guarantees this
# shape; Pydantic then checks the rules the schema can't (no empty fields).
DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "body": {"type": "string"},
        "next_step": {"type": "string"},
        "missing_info": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["subject", "body", "next_step", "missing_info"],
    "additionalProperties": False,
}


@dataclass
class ModelReply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str | None = None


class Model(Protocol):
    def generate(self, system: str, user: str) -> ModelReply: ...


class ClaudeModel:
    """The real model: one Messages API call per attempt."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        effort: str = DEFAULT_EFFORT,
        client: anthropic.Anthropic | None = None,
    ):
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.client = client or anthropic.Anthropic()

    def generate(self, system: str, user: str) -> ModelReply:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": DRAFT_SCHEMA},
            },
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return ModelReply(
            text=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            stop_reason=response.stop_reason,
        )


@dataclass
class DraftResult:
    meeting: Meeting
    draft: Draft | None
    attempts: int
    input_tokens: int
    output_tokens: int
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.draft is not None


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")


def _day(d: date) -> str:
    return f"{d.isoformat()} ({d.strftime('%A')})"


def build_prompts(meeting: Meeting, today: date) -> tuple[str, str]:
    """Fill the prompt templates in prompts/ for one meeting."""
    system = Template(_prompt("draft_followup_system.md")).substitute(
        relay_facts=_prompt("relay_facts.md").strip(),
    )
    user = Template(_prompt("draft_followup_user.md")).substitute(
        today=_day(today),
        contact=meeting.contact,
        company=meeting.company,
        date=_day(meeting.date),
        days_ago=(today - meeting.date).days,
        owner=meeting.owner,
        notes=meeting.notes.strip() or "(no notes were taken)",
    )
    return system, user


def draft_followup(meeting: Meeting, model: Model, today: date, retries: int = 1) -> DraftResult:
    """Ask the model for a draft and validate it. Retry once if it's invalid.

    On a retry, the validation error is sent back so the model can fix it.
    If every attempt fails, the result carries the error instead of a draft:
    a bad reply never becomes a draft.
    """
    system, user = build_prompts(meeting, today)
    prompt = user
    input_tokens = output_tokens = 0
    error = None

    for attempt in range(1, retries + 2):
        reply = model.generate(system, prompt)
        input_tokens += reply.input_tokens
        output_tokens += reply.output_tokens
        if reply.stop_reason == "max_tokens":
            # Cut off before finishing: say so plainly instead of "invalid JSON".
            error = "reply was cut off at the token limit (max_tokens)"
            continue
        try:
            draft = Draft.model_validate_json(reply.text)
            return DraftResult(meeting, draft, attempt, input_tokens, output_tokens)
        except ValidationError as e:
            error = _short_error(e)
            prompt = (
                f"{user}\n\nYour previous reply was not valid: {error}\n"
                "Reply again with valid JSON that has a non-empty subject, body and next_step."
            )

    return DraftResult(meeting, None, attempt, input_tokens, output_tokens, error=error)


def _short_error(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:3]:
        where = ".".join(str(p) for p in err["loc"]) or "reply"
        parts.append(f"{where}: {err['msg']}")
    return "; ".join(parts)
