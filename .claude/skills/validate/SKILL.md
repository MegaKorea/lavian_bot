---
name: validate
description: Stage 5 (Validate, Gate 4) for LAVIAN-BOT — validator subagent re-runs tests, proves each acceptance criterion, and moves TASK → done or REQ → validated. TRIGGER when the user asks to validate/close/finish a TASK or REQ.
argument-hint: "TASK-XXX-YY | REQ-XXX"
---

1. Gate: `node scripts/spec.mjs gate validate $ARGUMENTS`. On FAIL: stop and explain.
2. Delegate to the **`validator` subagent**: "Validate $ARGUMENTS for LAVIAN-BOT following your role file."
3. Report: AC → evidence table, test results, final status.
4. If a TASK became `done` and all sibling tasks are done, suggest `/validate REQ-XXX`.
5. Remind the user about the two-commit dance if the tier is a submodule (don't commit unless asked).
