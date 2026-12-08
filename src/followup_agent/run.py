"""One drafting run, with its cost cap.

Three limits keep a run cheap even if something goes wrong:
- each request has a token limit (max_tokens in ClaudeModel)
- each run drafts at most `limit` meetings
- each run stops starting new drafts once it has used `max_run_tokens`

Every run is logged to output/runs.jsonl with its tokens and estimated cost.
"""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from followup_agent.drafting import DraftResult, Model, draft_followup
from followup_agent.models import Meeting

# USD per million tokens (input, output), for prompts under 100K tokens.
# Source: https://platform.claude.com/docs/en/about-claude/pricing (December 2026)
PRICES_PER_MTOK = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

DEFAULT_LIMIT = 10
DEFAULT_MAX_RUN_TOKENS = 50_000


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    prices = PRICES_PER_MTOK.get(model)
    if prices is None:
        return None
    return (input_tokens * prices[0] + output_tokens * prices[1]) / 1_000_000


@dataclass
class Run:
    model: str
    today: date
    results: list[DraftResult] = field(default_factory=list)
    skipped_for_limit: int = 0
    stopped_for_budget: int = 0

    @property
    def input_tokens(self) -> int:
        return sum(r.input_tokens for r in self.results)

    @property
    def output_tokens(self) -> int:
        return sum(r.output_tokens for r in self.results)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cost(self) -> float | None:
        return estimate_cost(self.model, self.input_tokens, self.output_tokens)

    def summary(self) -> dict:
        return {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": self.model,
            "today": self.today.isoformat(),
            "drafted": sum(r.ok for r in self.results),
            "failed": sum(not r.ok for r in self.results),
            "attempts": sum(r.attempts for r in self.results),
            "skipped_for_limit": self.skipped_for_limit,
            "stopped_for_budget": self.stopped_for_budget,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost, 6) if self.cost is not None else None,
        }


def draft_meetings(
    meetings: list[Meeting],
    model: Model,
    model_name: str,
    today: date,
    limit: int = DEFAULT_LIMIT,
    max_run_tokens: int = DEFAULT_MAX_RUN_TOKENS,
    on_result=lambda result: None,
) -> Run:
    """Draft the oldest meetings first, within the run's limits."""
    run = Run(model=model_name, today=today)
    run.skipped_for_limit = max(0, len(meetings) - limit)
    queue = meetings[:limit]
    for i, meeting in enumerate(queue):
        if run.tokens >= max_run_tokens:
            run.stopped_for_budget = len(queue) - i
            break
        result = draft_followup(meeting, model, today=today)
        run.results.append(result)
        on_result(result)
    return run


def log_run(run: Run, path: Path) -> dict:
    summary = run.summary()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary) + "\n")
    return summary


def read_runs(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
