"""Command line entry point.

    uv run followup-agent draft --today 2026-12-08
"""

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from followup_agent.data import load_meetings, load_sent_emails
from followup_agent.drafting import DEFAULT_MODEL, ClaudeModel, DraftResult, draft_followup
from followup_agent.gaps import DEFAULT_DAYS, find_gaps

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="followup-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    draft = sub.add_parser("draft", help="Find meetings with no follow-up and draft one for each.")
    draft.add_argument("--today", type=date.fromisoformat, default=date.today(),
                       help="Date to check against, YYYY-MM-DD. The sample data is written for 2026-12-08.")
    draft.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Days before a follow-up is due.")
    draft.add_argument("--limit", type=int, default=10, help="Most drafts to write in one run.")
    draft.add_argument("--model", default=DEFAULT_MODEL)

    args = parser.parse_args(argv)
    if args.command == "draft":
        return run_draft(args)
    return 1


def run_draft(args: argparse.Namespace) -> int:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-"):
        print("No API key found. Copy .env.example to .env and paste your key.", file=sys.stderr)
        return 1

    gaps = find_gaps(load_meetings(), load_sent_emails(), today=args.today, days=args.days)
    print(f"{len(gaps)} meetings have no follow-up after {args.days} days (as of {args.today}).")
    if not gaps:
        return 0
    if len(gaps) > args.limit:
        print(f"Drafting the oldest {args.limit}; the rest wait for the next run.")
        gaps = gaps[: args.limit]

    model = ClaudeModel(model=args.model)
    results: list[DraftResult] = []
    for meeting in gaps:
        print(f"\n— {meeting.id} · {meeting.contact}, {meeting.company} ({meeting.date})")
        result = draft_followup(meeting, model, today=args.today)
        results.append(result)
        if result.ok:
            if result.attempts > 1:
                print(f"  (needed {result.attempts} attempts)")
            print(f"  Subject: {result.draft.subject} ({len(result.draft.body.split())} words)")
            print(f"  Next step: {result.draft.next_step}")
            if result.draft.missing_info:
                print(f"  Missing: {', '.join(result.draft.missing_info)}")
        else:
            print(f"  Failed after {result.attempts} attempts: {result.error}")

    path = save_drafts(results, args.model)
    tokens_in = sum(r.input_tokens for r in results)
    tokens_out = sum(r.output_tokens for r in results)
    ok = sum(r.ok for r in results)
    print(f"\n{ok}/{len(results)} drafted. Tokens: {tokens_in} in, {tokens_out} out. Saved to {path}")
    return 0


def save_drafts(results: list[DraftResult], model: str) -> Path:
    OUTPUT_DIR.mkdir(exist_ok=True)
    path = OUTPUT_DIR / "drafts.json"
    records = [
        {
            "meeting_id": r.meeting.id,
            "contact": r.meeting.contact,
            "company": r.meeting.company,
            "draft": r.draft.model_dump() if r.draft else None,
            "error": r.error,
            "attempts": r.attempts,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "model": model,
        }
        for r in results
    ]
    path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


if __name__ == "__main__":
    sys.exit(main())
