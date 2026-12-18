---
name: architect
description: Stage 2 (Design) for LAVIAN-BOT — produce DESIGN-XXX, ADRs and TASK files for a confirmed REQ via the architect subagent. TRIGGER when the user asks to design/plan/break down a confirmed REQ. DO NOT TRIGGER when the REQ is not confirmed.
argument-hint: "REQ-XXX"
---

## Steps
1. Gate: `node scripts/spec.mjs gate design $ARGUMENTS`. On FAIL: stop and tell the user what unblocks it.
2. Delegate to the **`architect` subagent** (Agent tool, `subagent_type: architect`) with the prompt:
   "Design $ARGUMENTS for LAVIAN-BOT following your role file. Return the DESIGN path, ADRs, task table and AC coverage."
3. Run `node scripts/spec.mjs lint`; if errors, send them back to the architect subagent (SendMessage) to fix.
4. Offer a design review: run `/review DESIGN-XXX` (recommended for size L).
5. Present the design summary + task table and ask the user to approve (Gate 2).
   On explicit approval: `node scripts/spec.mjs set DESIGN-XXX approved`.
6. Next: `/implement TASK-XXX-01` (tasks with no pending dependencies can run in parallel — see `/implement`).
