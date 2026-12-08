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
```

The sample data is written for 2026-12-08, so pass that date to get the expected 8 meetings. Drafts are saved to `output/drafts.json`, which git ignores.

## Layout

```
data/      sample meetings and sent emails (fictional)
prompts/   the prompt sent to Claude
src/       the agent
tests/     pytest tests (use a fake model, so they cost nothing)
```
