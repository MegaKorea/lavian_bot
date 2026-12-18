---
description: Persist state for a clean handoff — update spec files and write spec/SESSION.md.
---

End-of-session checklist:

1. Spec files touched this session: make sure TASK statuses are true (use `node scripts/spec.mjs set`),
   DESIGN drift is noted under `## Changelog`, new decisions have ADRs.
2. `node scripts/spec.mjs lint` → fix every error.
3. `CLAUDE.md`: update only if a durable rule, tier, or convention changed (keep it short).
4. Overwrite `spec/SESSION.md` using exactly these sections:
   - `## Completed` — what got done (IDs + one line each)
   - `## In Progress` — exact file + line / task + status for anything unfinished
   - `## Uncommitted work` — per tier, from `node scripts/tier.mjs status`
   - `## Open Questions`
   - `## Known Issues`
   - `## Resume Prompt` — 3–6 lines the next session can act on directly
5. Verify each file was written; list them.

Do not end until all files are written and verified.
