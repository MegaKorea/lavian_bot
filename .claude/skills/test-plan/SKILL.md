---
name: test-plan
description: Write the test plan TEST-XXX-YY for a LAVIAN-BOT task via the test-planner subagent (every AC → ≥1 test case). TRIGGER when the user asks for a test plan/test strategy for a TASK.
argument-hint: "TASK-XXX-YY"
---

1. Check the task exists: `node scripts/spec.mjs show $ARGUMENTS`.
2. Delegate to the **`test-planner` subagent**: "Write the test plan for $ARGUMENTS following your role file."
3. Report the path and the AC → TC matrix. Flag any AC without a case.
