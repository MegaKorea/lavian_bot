---
name: spec-write
description: Stage 1 (Spec) for LAVIAN-BOT — turn a feature/change request or an M+ bug into a REQ-XXX.md and get it confirmed by the user (Gate 1). TRIGGER when the user asks for a new feature, enhancement, behavior change, or a multi-file bug fix. DO NOT TRIGGER for XS/S fixes (use hotfix) or questions.
argument-hint: "<feature or change description>"
---

You run **Stage 1 — Spec** in the main conversation (it is interactive: the user must answer and confirm).

## Steps
1. Read `.claude/agents/spec-writer.md` and follow it as your role for this step.
   (Run it inline, not as a subagent — the questions must reach the user.)
2. If `CLAUDE.md` → Project Overview is still TODO, ask the user for it first (one short paragraph is enough)
   and write it into `CLAUDE.md`.
3. Draft the REQ for: **$ARGUMENTS**
4. Show the user: REQ path, summary, acceptance criteria, and all open questions **in one message** with defaults.
5. Apply their answers. When the user explicitly confirms:
   `node scripts/spec.mjs set REQ-XXX confirmed` → Gate 1 passed.
6. Suggest the next step: `/architect REQ-XXX`.

Never set `confirmed` without an explicit "yes/ok/đồng ý" from the user for this REQ.
