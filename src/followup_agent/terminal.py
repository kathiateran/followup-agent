"""Terminal version of the review: go through pending drafts one by one."""

import os
import shlex
import subprocess
import tempfile
import textwrap
from collections.abc import Callable

from followup_agent.review import (
    DraftRecord, ReviewError, Status, approve, edit, find_placeholders, reject,
)

EDIT_HELP = """\
# Edit the email below, then save and close the editor.
# Lines starting with # are ignored. Keep the "Subject:" and "Next step:"
# lines, and keep the body under the --- line.
"""


def to_edit_text(record: DraftRecord) -> str:
    d = record.draft
    return f"{EDIT_HELP}Subject: {d.subject}\nNext step: {d.next_step}\n---\n{d.body}\n"


def from_edit_text(text: str) -> dict[str, str]:
    """Read the edited file back into subject, next_step and body."""
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    if "---" not in lines:
        raise ReviewError("the --- line between the header and the body is missing")
    split = lines.index("---")
    fields = {}
    for line in lines[:split]:
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key == "subject":
            fields["subject"] = value.strip()
        elif key == "next step":
            fields["next_step"] = value.strip()
    fields["body"] = "\n".join(lines[split + 1:]).strip()
    return fields


def open_in_editor(text: str) -> str:
    editor = os.environ.get("EDITOR", "nano")
    with tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = f.name
    try:
        subprocess.run([*shlex.split(editor), path], check=True)
        with open(path, encoding="utf-8") as f:
            return f.read()
    finally:
        os.unlink(path)


def show(record: DraftRecord, position: str, out: Callable[[str], None]) -> None:
    d = record.draft
    wrap = lambda s: textwrap.fill(s, 88, replace_whitespace=False) if s else "(no notes)"
    out("\n" + "=" * 88)
    out(f"{position}  {record.contact}, {record.company}  ·  met {record.meeting_date}"
        f"  ·  owner {record.owner}")
    out("-" * 88)
    out("MEETING NOTES")
    out(wrap(record.notes))
    out("-" * 88)
    out(f"To: {record.email}")
    out(f"Subject: {d.subject}")
    out("")
    out(d.body)
    out("")
    out(f"Next step: {d.next_step}")
    if d.missing_info:
        out("Missing:")
        for item in d.missing_info:
            out(f"  - {item}")
    placeholders = find_placeholders(d)
    if placeholders:
        out(f"Placeholders to fill before it can be sent: {', '.join(placeholders)}")
    out("-" * 88)


def review_pending(
    records: list[DraftRecord],
    save: Callable[[list[DraftRecord]], None],
    ask: Callable[[str], str] = input,
    editor: Callable[[str], str] = open_in_editor,
    out: Callable[[str], None] = print,
) -> list[DraftRecord]:
    """Walk through pending drafts. Saves after every decision, so quitting keeps progress."""
    records = list(records)
    pending = [i for i, r in enumerate(records) if r.status == Status.PENDING]
    if not pending:
        out("No pending drafts. Run 'followup-agent draft' first.")
        return records

    for n, i in enumerate(pending, start=1):
        show(records[i], f"[{n}/{len(pending)}]", out)
        while True:
            choice = ask("(a)pprove  (e)dit  (r)eject  (s)kip  (q)uit > ").strip().lower()
            try:
                if choice == "a":
                    records[i] = approve(records[i])
                    out("Approved.")
                elif choice == "e":
                    changes = from_edit_text(editor(to_edit_text(records[i])))
                    records[i] = edit(records[i], **changes)
                    out("Saved your edited version.")
                elif choice == "r":
                    records[i] = reject(records[i], ask("Why are you rejecting it? > "))
                    out("Rejected.")
                elif choice == "s":
                    out("Skipped; it stays pending.")
                    break
                elif choice == "q":
                    out("Stopped. Your decisions so far are saved.")
                    return records
                else:
                    out("Type a, e, r, s or q.")
                    continue
            except (ReviewError, ValueError) as e:
                out(f"Not saved: {e}")
                continue
            save(records)
            break
    out("\nThat's every pending draft.")
    return records
