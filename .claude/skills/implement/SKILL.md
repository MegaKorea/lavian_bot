---
name: implement
description: Stage 3 (Implement) for LAVIAN-BOT — implement one or more TASK-XXX-YY via implementer subagents, stack-aware (tier → stack from .claude/tiers.json). Accepts several IDs or a DESIGN-XXX to run all ready tasks, in parallel when independent. TRIGGER when the user asks to implement/build an existing TASK. DO NOT TRIGGER when no TASK exists.
argument-hint: "TASK-XXX-YY [TASK-…] | DESIGN-XXX"
---

## Steps
1. Resolve the task list from **$ARGUMENTS**:
   - `DESIGN-XXX` → every TASK of it whose gate passes (`node scripts/spec.mjs ready DESIGN-XXX`).
   - otherwise the listed TASK IDs.
2. For each task: `node scripts/spec.mjs gate implement <TASK>`. Drop and report failures.
3. Batch: tasks that target **different tiers** and don't depend on each other go in **one message as parallel
   Agent calls**; tasks on the same tier run sequentially.
   - implementer subagent prompt: "Implement <TASK> for LAVIAN-BOT following your role file."
   - in parallel, for size M+ tasks without a TEST plan, also launch a `test-planner` subagent for that task.
4. Collect results. For any `blocked` task, show its open questions to the user.
5. Next: `/review <TASK>` for each implemented task.

Do not implement in the main thread — subagents keep each task's context isolated and let tiers run in parallel.
