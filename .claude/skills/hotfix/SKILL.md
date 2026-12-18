---
name: hotfix
description: Fast path for XS/S bug fixes in LAVIAN-BOT (≤3 files, no new API/state) — fix directly, prove it with a test, and leave a one-line trace in spec/HOTFIXES.md. TRIGGER for small bugs/typos/tweaks. DO NOT TRIGGER if the fix needs a new API, new state, or touches >3 files (use spec-write).
argument-hint: "<bug description>"
---

1. Re-size honestly. If it turns out M+ (new API/state, >3 files, design choice), stop and switch to `/spec-write`.
2. Find the tier (`.claude/tiers.json`) and read its stack profile `.claude/stacks/<stack>.md`.
3. Reproduce first: write (or identify) a failing test that shows the bug.
4. Fix with the smallest change. Run the stack's checks — all green.
5. Append one row to `spec/HOTFIXES.md`: `| date | tier | short description | files | test |`.
6. Report the diff summary. Don't commit unless asked.

Bug: **$ARGUMENTS**
