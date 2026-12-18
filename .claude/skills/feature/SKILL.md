---
name: feature
description: End-to-end pipeline orchestrator for LAVIAN-BOT — runs spec → design → (implement ∥ test-plan) → review → validate for one feature, pausing only at the two human gates. TRIGGER when the user asks for a new feature/enhancement and wants it carried through, or says "làm tính năng …". DO NOT TRIGGER for XS/S fixes.
argument-hint: "<feature description>"
---

Drive **$ARGUMENTS** through the whole pipeline. Keep the user informed with one line per stage.

1. **Spec** — run `/spec-write $ARGUMENTS`. ⏸ Wait for the user to confirm the REQ (Gate 1).
2. **Design** — run `/architect REQ-XXX` (includes `/review DESIGN-XXX` for size L). ⏸ Wait for approval (Gate 2).
3. **Implement** — `/implement DESIGN-XXX` (parallel across tiers, test plans alongside).
   Repeat until every task is `implemented` or `blocked`; surface blockers to the user immediately.
4. **Review** — `/review` each implemented task (auto fix loop, max 2 rounds).
5. **Validate** — `/validate` each reviewed task, then `/validate REQ-XXX`.
6. Finish with: `node scripts/spec.mjs status`, a summary of what changed per tier, and ask whether to commit
   (two-commit dance per submodule tier).

Only the two ⏸ points need the user — everything else proceeds automatically. If any gate fails unexpectedly, stop and report.
