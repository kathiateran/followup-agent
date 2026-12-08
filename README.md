# followup-agent

Finds sales meetings that never got a follow-up email, drafts one with Claude, and holds every draft until a person approves, edits or rejects it. All data in this repo is made up.

> Work in progress. The full write-up (screenshot, approval step, tests, cost per run) comes when the project is finished.

## Stack

Python 3.12, [uv](https://docs.astral.sh/uv/), the Anthropic Python SDK, Pydantic, FastAPI, pytest.

## Run it

```bash
# 1. Install dependencies
uv sync

# 2. Add your API key
cp .env.example .env   # then paste your key into .env

# 3. Run the tests (they use a fake model and cost nothing)
uv run pytest

# 4. Draft follow-ups for the sample data
uv run followup-agent draft --today 2026-12-08

# 5. Review each draft on the review screen (http://127.0.0.1:8000)
uv run followup-agent serve

#    ...or in the terminal
uv run followup-agent review

# 6. See what's ready to send
uv run followup-agent status
```

The sample data is written for 2026-12-08, so pass that date to get the expected 8 meetings. Output goes to `output/`, which git ignores.

## The approval step

Nothing is sent and nothing is "ready to send" until a person signs off.

- Every draft starts as **pending**.
- A reviewer **approves** it as written, **edits** it, or **rejects** it with a note saying why.
- Only approved and edited drafts go into `output/ready_to_send.json`.
- A draft that still has a `[placeholder]` (like a price Claude wasn't allowed to guess) can't be approved: the reviewer has to fill it in first.
- Decisions are final, so a rejected draft can never become ready to send. An edited draft keeps Claude's original next to the reviewer's version.
- Running `draft` again skips meetings that already have a draft, so you never pay twice for the same meeting. `--redraft` replaces drafts that are still pending.

## Layout

```
data/      sample meetings and sent emails (fictional)
prompts/   the prompt sent to Claude
src/       the agent
tests/     pytest tests (use a fake model, so they cost nothing)
```
