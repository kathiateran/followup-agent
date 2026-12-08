"""Command line entry point.

    uv run followup-agent draft --today 2026-12-08   # draft follow-ups, all pending
    uv run followup-agent review                      # approve, edit or reject each one
    uv run followup-agent status                      # counts and what's ready to send
    uv run followup-agent serve                       # the review screen, in your browser
"""

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from followup_agent.data import load_meetings, load_sent_emails
from followup_agent.drafting import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, ClaudeModel, DraftResult
from followup_agent.gaps import DEFAULT_DAYS, find_gaps
from followup_agent.run import (
    DEFAULT_LIMIT, DEFAULT_MAX_RUN_TOKENS, draft_meetings, log_run, read_runs,
)
from followup_agent.review import DraftRecord, Status, Store, counts, ready_to_send
from followup_agent.terminal import review_pending

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"
RUNS_LOG = OUTPUT_DIR / "runs.jsonl"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="followup-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    draft = sub.add_parser("draft", help="Find meetings with no follow-up and draft one for each.")
    draft.add_argument("--today", type=date.fromisoformat, default=date.today(),
                       help="Date to check against, YYYY-MM-DD. The sample data is written for 2026-12-08.")
    draft.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Days before a follow-up is due.")
    draft.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Most drafts to write in one run.")
    draft.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS,
                       help="Token limit for each request to Claude, thinking included.")
    draft.add_argument("--max-run-tokens", type=int, default=DEFAULT_MAX_RUN_TOKENS,
                       help="Stop starting new drafts once the run has used this many tokens.")
    draft.add_argument("--model", default=DEFAULT_MODEL)
    draft.add_argument("--redraft", action="store_true",
                       help="Replace drafts that are still pending. Reviewed drafts are never replaced.")

    sub.add_parser("review", help="Approve, edit or reject each pending draft.")
    sub.add_parser("status", help="Show how many drafts are in each status.")
    serve = sub.add_parser("serve", help="Open the review screen in your browser.")
    serve.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    store = Store(OUTPUT_DIR)
    if args.command == "draft":
        return run_draft(args, store)
    if args.command == "review":
        review_pending(store.load(), save=store.save)
        return run_status(store)
    if args.command == "status":
        return run_status(store)
    if args.command == "serve":
        return run_serve(store, args.port)
    return 1


def run_draft(args: argparse.Namespace, store: Store) -> int:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-"):
        print("No API key found. Copy .env.example to .env and paste your key.", file=sys.stderr)
        return 1

    records = store.load()
    if args.redraft:
        records = [r for r in records if r.status != Status.PENDING]
    queued = {r.meeting_id for r in records}

    gaps = find_gaps(load_meetings(), load_sent_emails(), today=args.today, days=args.days)
    print(f"{len(gaps)} meetings have no follow-up after {args.days} days (as of {args.today}).")
    todo = [m for m in gaps if m.id not in queued]
    if len(todo) < len(gaps):
        print(f"{len(gaps) - len(todo)} already have a draft in the queue; skipping them.")
    if not todo:
        return run_status(store)
    if len(todo) > args.limit:
        print(f"Drafting the oldest {args.limit}; the rest wait for the next run.")

    model = ClaudeModel(model=args.model, max_tokens=args.max_tokens)
    run = draft_meetings(
        todo, model, model_name=args.model, today=args.today,
        limit=args.limit, max_run_tokens=args.max_run_tokens, on_result=print_result,
    )
    records += [DraftRecord.from_result(r, model=args.model) for r in run.results if r.ok]
    store.save(records)
    save_failures([r for r in run.results if not r.ok])
    summary = log_run(run, RUNS_LOG)

    print(f"\n{summary['drafted']}/{len(run.results)} drafted. "
          f"Tokens: {run.input_tokens:,} in, {run.output_tokens:,} out. Estimated cost: {_usd(run.cost)}.")
    if run.skipped_for_limit:
        print(f"{run.skipped_for_limit} left for the next run (--limit {args.limit}).")
    if run.stopped_for_budget:
        print(f"Stopped early: the run reached its token budget (--max-run-tokens {args.max_run_tokens:,}). "
              f"{run.stopped_for_budget} not drafted.")
    print("Every draft is pending. Review them with 'uv run followup-agent serve' or 'review'.")
    return 0


def print_result(result: DraftResult) -> None:
    m = result.meeting
    print(f"\n— {m.id} · {m.contact}, {m.company} ({m.date})")
    if not result.ok:
        print(f"  Failed after {result.attempts} attempts: {result.error}")
        return
    if result.attempts > 1:
        print(f"  (needed {result.attempts} attempts)")
    print(f"  Subject: {result.draft.subject} ({len(result.draft.body.split())} words)")
    print(f"  Next step: {result.draft.next_step}")
    if result.draft.missing_info:
        print(f"  Missing: {', '.join(result.draft.missing_info)}")


def _usd(cost: float | None) -> str:
    return "unknown for this model" if cost is None else f"${cost:.4f}"


def save_failures(failures: list[DraftResult]) -> None:
    path = OUTPUT_DIR / "failed_drafts.json"
    records = [{"meeting_id": r.meeting.id, "error": r.error, "attempts": r.attempts}
               for r in failures]
    path.write_text(json.dumps(records, indent=2), encoding="utf-8")


def run_status(store: Store) -> int:
    records = store.load()
    c = counts(records)
    print(f"\nPending {c['pending']} · Approved {c['approved']} · Edited {c['edited']}"
          f" · Rejected {c['rejected']}")
    ready = ready_to_send(records)
    print(f"Ready to send: {len(ready)} (in {store.ready_path.relative_to(OUTPUT_DIR.parent)})")
    for r in ready:
        print(f"  {r['meeting_id']} → {r['to']}: {r['subject']}")

    runs = read_runs(RUNS_LOG)
    if runs:
        tokens = sum(r["input_tokens"] + r["output_tokens"] for r in runs)
        costs = [r["cost_usd"] for r in runs if r["cost_usd"] is not None]
        print(f"Drafting runs: {len(runs)}, {tokens:,} tokens, about ${sum(costs):.4f} in total"
              f" (log: {RUNS_LOG.relative_to(OUTPUT_DIR.parent)})")
    return 0


def run_serve(store: Store, port: int) -> int:
    import uvicorn

    from followup_agent.web import create_app

    print(f"Review screen: http://127.0.0.1:{port}  (Ctrl+C to stop)")
    uvicorn.run(create_app(store), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
