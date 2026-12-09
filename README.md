# followup-agent

An agent that finds sales meetings nobody followed up on, drafts the follow-up email with Claude, and holds every draft until a person approves, edits or rejects it. Nothing is ready to send without a human sign-off.

All the data is made up: the people, the companies, and the product being sold (a booking and reminders tool called **Relay**).

![The review screen](docs/follow-up-agent-test-1.png)
![The Edit / Approve screen](docs/follow-up-agent-test-2.png)

## What it does and why

Salespeople meet a prospect, mean to follow up, and don't. A late follow-up is worth less, and a missing one is worth nothing. Writing them is the easy part to automate; sending something wrong to a real prospect is the expensive part to get wrong.

So the agent splits the work:

1. **Find the gaps (plain Python, no AI).** Meetings at least 3 days old with no follow-up email. This part is deterministic, free and fully tested.
2. **Draft (Claude Haiku 5.5).** For each gap, Claude reads the meeting notes and a product fact sheet, and returns a subject, body, suggested next step and a list of anything missing. It may only state facts from those two sources; anything else (a price, a discount) becomes a `[placeholder]`.
3. **Review (a person).** Every draft starts as *pending*. A reviewer approves it, edits it, or rejects it with a note. Only approved and edited drafts reach the ready-to-send list.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and an API key from the [Claude Console](https://platform.claude.com).

```bash
uv sync
cp .env.example .env        # paste your API key into .env

uv run pytest               # 76 tests, no API calls, free

uv run followup-agent draft --today 2026-12-08   # draft follow-ups
uv run followup-agent serve                      # review them at http://127.0.0.1:8000
uv run followup-agent status                     # what's ready to send, and what it cost
```

The sample data is written for 2026-12-08, so pass that date to get the expected 8 meetings. There's also a terminal version of the review: `uv run followup-agent review`.

## Why every draft needs approval

Because the drafts are good but not always right, and the mistakes look plausible. From the final prompt's run on the sample data:

- **Greenleaf Grocers** said *customers* can send an "on the way" text. In Relay, the business sends it. A real feature, applied to the wrong person.
- **Orbit Learning** asked "which times suit you and they".
- **5 of 8** drafts needed a price or discount the model isn't allowed to guess, so they contain placeholders like `[annual discount details]`.

The review screen is built around catching these:

- The **meeting notes sit next to the draft**, so you check the email against its source, not against memory.
- **Placeholders are highlighted** and **block Approve**. You fill them in with Edit; a draft with a placeholder can never be approved, because it would go out with `[price]` in it.
- **Rejecting needs a note**, so the salesperson knows what to fix.
- **Decisions are final.** A rejected draft can't be approved later, and an edited draft keeps Claude's original next to your version, so you can always see what a person changed.
- Keyboard shortcuts for the routine cases: **A** approve, **E** edit, **R** reject, **J/K** next and previous.

The same rules apply in the terminal and the browser: both go through one module (`review.py`), so the screen can't approve anything the rules wouldn't.

## How it's tested

76 tests, all using a **fake model**, so the test suite never calls the API and costs nothing.

| Rule | Where it's tested |
|---|---|
| Meetings already followed up are never flagged | `test_gaps.py`, and end to end in `test_run.py` |
| Every draft has a next step | `test_drafting.py` (an empty next step is rejected), `test_run.py` |
| A rejected draft never becomes ready to send | `test_review.py`, and through the API in `test_web.py` |
| Bad model output is handled | `test_drafting.py`: invalid JSON, missing fields, cut-off replies, two failures in a row |
| A placeholder can't be approved | `test_review.py`, `test_terminal.py`, `test_web.py` |
| The cost cap holds | `test_run.py`: draft limit, run token budget, retries counted |

The gap finder's tests were written before the gap finder (see the commit history). The end-to-end test runs the real `draft` command on the sample data with a fake model that returns bad output for one meeting.

## What broke and how I fixed it

I ran the agent on the sample data after each change and saved every run in [`docs/runs/`](docs/runs/).

| Run | Prompt | Drafted first try | Over 150 words | Tokens in / out | Cost |
|---|---|---|---|---|---|
| 1 | v1: notes only | 7 of 8 | 0 | 8,585 / 4,140 | $0.0029 |
| 2 | v2: + product facts, today's date | 5 of 8 (1 failed) | 5 | 20,518 / 6,839 | $0.0055 |
| 3 | v3: + effort low, tighter rules | **8 of 8** | 1 | 15,306 / 3,827 | **$0.0034** |

**Run 1: wrong dates, invented days, vague "missing info".** Claude didn't know today's date, so a meeting from last week became *esta semana* ("this week"). Some drafts proposed "Thursday" or "Tuesday" out of nowhere. And with no product knowledge, drafts listed "confirm Relay supports X" as missing information, while some claimed it did anyway. *Fix:* the prompt now gets today's date and how many days ago the meeting was; drafts ask the prospect for times instead of proposing them; and [`prompts/relay_facts.md`](prompts/relay_facts.md) lists what the product does and doesn't do, so Claude can answer honestly (Relay doesn't offer single sign-on, and the email now says so).

**Run 2: empty replies.** One draft failed twice with `Invalid JSON: EOF at column 0`, and two more needed a retry. The token counts gave it away: every failed attempt used exactly 1,024 output tokens, the per-request limit. Haiku 5.5 thinks before it answers, thinking tokens count toward `max_tokens`, and the longer prompt sometimes spent the whole budget thinking and returned no text at all. *Fix:* effort set to `low` and the limit raised to 2,048. A cut-off reply now reports "cut off at the token limit" instead of a misleading JSON error, and is retried.

**Run 2 also turned into feature lists**, with 5 of 8 emails over 150 words, because Claude now knew every feature. *Fix:* mention only the facts that answer what the prospect asked about.

**What I didn't fix.** Run 3 still had one draft over length and one misapplied product fact. I stopped tuning the prompt there on purpose: each new rule fixed one draft and risked others, and this is exactly the kind of mistake the review step catches in seconds.

## Cost

About **$0.003 per run** of 8 drafts on Claude Haiku 5.5, or roughly $0.0004 per draft. At that rate, a team drafting 50 follow-ups a day spends about $0.65 a month.

Three limits keep a run cheap even when something goes wrong:

- **Per request:** at most 2,048 output tokens, thinking included (`--max-tokens`).
- **Per run:** at most 10 drafts (`--limit`), and no new drafts start once the run has used 50,000 tokens (`--max-run-tokens`).
- **Never twice:** a meeting that already has a draft is skipped, so re-running doesn't pay for the same work again.

Every run is logged to `output/runs.jsonl` with its tokens and estimated cost, and `followup-agent status` shows the total. The Console account also has a monthly spending limit as a final backstop.

## How this was built

I planned this project and built it with Claude Code over two days. Claude Code wrote the code, which is why the commits list Claude as the author. I set the direction, ran the agent, and reviewed the results at every step. I reviewed each piece before moving on: the gap finder's tests before its code, the approval rules, the review screen and the cost cap.

## Project layout

```
data/        sample meetings and sent emails (fictional), with an edge-case table
prompts/     the system prompt, the per-meeting prompt and the product fact sheet
src/followup_agent/
  gaps.py      find meetings with no follow-up (plain Python)
  drafting.py  ask Claude for a draft, validate it with Pydantic, retry once
  review.py    the approval rules: pending, approved, edited, rejected
  run.py       the cost cap and run log
  web.py       the review screen's API; static/review.html is the page
  terminal.py  the terminal review
  cli.py       the followup-agent command
tests/       76 tests, fake model only
docs/runs/   the saved output of each real run
```

## Stack

Python 3.12, [uv](https://docs.astral.sh/uv/), the Anthropic Python SDK (structured output), Pydantic, FastAPI with one HTML page (no framework, no build step), pytest.
