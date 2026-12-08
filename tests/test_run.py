"""Cost cap and end-to-end tests. A fake model stands in for Claude, so these cost nothing."""

import json
from datetime import date

import pytest

from followup_agent import cli
from followup_agent.data import load_meetings, load_sent_emails
from followup_agent.drafting import ModelReply
from followup_agent.gaps import find_gaps
from followup_agent.review import Store
from followup_agent.run import draft_meetings, estimate_cost, log_run, read_runs

TODAY = date(2026, 12, 8)


def good_reply(n: int) -> str:
    return json.dumps({
        "subject": f"Follow-up {n}",
        "body": f"Hi, thanks for meeting with us. This is draft {n}.",
        "next_step": "Ask which times work for a call",
        "missing_info": [],
    })


class FakeModel:
    """Good replies by default; specific calls can return bad output instead."""

    def __init__(self, bad_calls: set[int] = frozenset(), tokens: tuple[int, int] = (1000, 300)):
        self.calls = 0
        self.bad_calls = bad_calls
        self.tokens = tokens

    def generate(self, system: str, user: str) -> ModelReply:
        self.calls += 1
        text = "{not json" if self.calls in self.bad_calls else good_reply(self.calls)
        return ModelReply(text, *self.tokens)


def gaps():
    return find_gaps(load_meetings(), load_sent_emails(), today=TODAY)


# --- Cost --------------------------------------------------------------------


def test_haiku_cost_estimate():
    # 1M input at $0.10 + 1M output at $0.50
    assert estimate_cost("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)


def test_unknown_model_has_no_cost_estimate():
    assert estimate_cost("some-other-model", 1000, 1000) is None


# --- Limits ------------------------------------------------------------------


def test_run_drafts_at_most_the_limit():
    model = FakeModel()
    run = draft_meetings(gaps(), model, "claude-haiku-5-5", TODAY, limit=3)
    assert len(run.results) == 3
    assert run.skipped_for_limit == 5
    assert model.calls == 3


def test_run_stops_starting_drafts_at_the_token_budget():
    # Each draft uses 1,300 tokens; the budget allows 3 to start.
    run = draft_meetings(gaps(), FakeModel(), "claude-haiku-5-5", TODAY, max_run_tokens=3_000)
    assert len(run.results) == 3
    assert run.stopped_for_budget == 5


def test_retries_count_toward_the_budget():
    run = draft_meetings(gaps()[:1], FakeModel(bad_calls={1}), "claude-haiku-5-5", TODAY)
    assert run.results[0].attempts == 2
    assert run.tokens == 2 * 1300


def test_run_log_appends_one_line_per_run(tmp_path):
    path = tmp_path / "runs.jsonl"
    for _ in range(2):
        log_run(draft_meetings(gaps()[:2], FakeModel(), "claude-haiku-5-5", TODAY), path)
    runs = read_runs(path)
    assert len(runs) == 2
    assert runs[0]["drafted"] == 2
    assert runs[0]["input_tokens"] == 2000
    assert runs[0]["cost_usd"] == pytest.approx(estimate_cost("claude-haiku-5-5", 2000, 600))


# --- The whole draft command, end to end -------------------------------------


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    """Run the real 'draft' command with a fake model and a temp output folder."""
    model = FakeModel(bad_calls={3, 4})  # meeting 3 fails twice: no draft for it
    monkeypatch.setattr(cli, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(cli, "RUNS_LOG", tmp_path / "runs.jsonl")
    monkeypatch.setattr(cli, "ClaudeModel", lambda **kwargs: model)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    return model, Store(tmp_path)


def test_draft_command_end_to_end(fake_cli):
    model, store = fake_cli
    assert cli.main(["draft", "--today", "2026-12-08"]) == 0

    records = store.load()
    followed_up = {e.meeting_id for e in load_sent_emails()}
    # 8 meetings flagged; one failed twice, so 7 drafts are queued
    assert len(records) == 7
    assert all(r.status == "pending" for r in records)
    assert all(r.draft.next_step.strip() for r in records)  # every draft has a next step
    assert not followed_up & {r.meeting_id for r in records}  # followed-up meetings never drafted
    assert json.loads(store.ready_path.read_text()) == []  # nothing ready until reviewed
    assert len(read_runs(cli.RUNS_LOG)) == 1


def test_draft_command_never_pays_twice_for_the_same_meeting(fake_cli):
    model, store = fake_cli
    cli.main(["draft", "--today", "2026-12-08"])
    calls_after_first_run = model.calls
    cli.main(["draft", "--today", "2026-12-08"])
    # Only the meeting that failed is tried again
    assert model.calls - calls_after_first_run == 1
    assert len(store.load()) == 8
