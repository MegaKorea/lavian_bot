---
name: review
description: Stage 2.5/4 (Review) for LAVIAN-BOT — independent read-only review by the reviewer subagent. DESIGN-XXX → architecture review; TASK-XXX-YY → code review against spec + stack checklist. TRIGGER when the user asks to review a design or a task's code.
argument-hint: "DESIGN-XXX | TASK-XXX-YY"
---

## Steps
1. Gate: `node scripts/spec.mjs gate review $ARGUMENTS`. On FAIL: stop and explain.
2. Delegate to the **`reviewer` subagent** (fresh context, read-only):
   "Review $ARGUMENTS for LAVIAN-BOT following your role file. Return the exact output format."
3. Record the verdict: append it (verbatim, with today's date) under `## Review log` in the DESIGN/TASK file.
4. Act on the verdict:
   - **TASK + APPROVED** → `node scripts/spec.mjs set $ARGUMENTS reviewed`; next `/validate $ARGUMENTS`.
   - **TASK + CHANGES NEEDED** → `node scripts/spec.mjs set $ARGUMENTS in-progress`; send the findings to an
     `implementer` subagent ("Address these review findings for $ARGUMENTS: …"), then review again.
     After 2 failed rounds, stop and ask the user.
   - **DESIGN** → show the verdict; approval (Gate 2) is still the user's call.
