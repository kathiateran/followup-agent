# Sample data

Everything here is fictional: people, companies and email addresses (all on the reserved `.example` domain). The seller is a made-up booking and reminders product called **Relay**.

The dates are written for a demo "today" of **2026-12-08**. Pass that date to the gap finder to get the expected results.

## Edge cases

| Meeting | Case | Flagged? |
|---|---|---|
| m01 | Followed up the next day | No |
| m02 | Followed up after 2 days | No |
| m03 | Meeting is today, not due yet | No |
| m04 | Empty notes | Yes |
| m05 | Notes in Spanish | Yes |
| m06 | Exactly 3 days ago (the boundary) | Yes |
| m07 | 2 days ago, not due yet | No |
| m08 | Followed up late (after 4 days) | No |
| m09 / m10 | Same contact twice: first meeting followed up, second not | m10 only |
| m20 | Scheduled for tomorrow | No |

Flagged on 2026-12-08: **m04, m05, m06, m10, m11, m13, m14, m18** (8 meetings).
