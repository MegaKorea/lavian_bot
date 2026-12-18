---
description: Orient at the start of a work session (state, next step, open questions). No code.
---

The SessionStart hook has already injected the spec status and the last handoff. Now:

1. Run `node scripts/spec.mjs status` and `node scripts/tier.mjs status` (fresh numbers).
2. Read `spec/SESSION.md` fully (if it exists) and `CLAUDE.md` → Project Overview.

Then answer in Vietnamese:
- Current project state in 5 bullets
- What we should work on next (from SESSION.md + the `Next` list of the status output)
- Open questions needing my input (include "Project Overview is TODO" if so)
- In-progress / blocked tasks with their tier

Do NOT write any code yet. Wait for my confirmation.
