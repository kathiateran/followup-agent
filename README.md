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

# 3. Run the tests
uv run pytest
```

## Layout

```
data/      sample meetings and sent emails (fictional)
prompts/   the prompt sent to Claude
src/       the agent
tests/     pytest tests (use a fake model, so they cost nothing)
```
