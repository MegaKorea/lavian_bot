---
paths:
  - "spec/**"
---

# Spec artifacts

- Create artifacts only via `node scripts/spec.mjs new <type> …` — it allocates the ID and copies the
  template from `spec/_templates/`. Then fill in the sections; keep every heading.
- Change status only via `node scripts/spec.mjs set <ID> <status>` (it enforces the state machine):
  - REQ: `draft → confirmed → validated` (`superseded` from any)
  - DESIGN: `draft → approved` (`superseded` from any)
  - TASK: `pending → in-progress → implemented → reviewed → done` (`blocked` from pending/in-progress;
    review rejection sends `implemented|reviewed → in-progress`)
  - TEST: `draft → ready`
  - ADR: `proposed → accepted → deprecated|superseded`
- `spec/SPEC.md` tables between `<!-- AUTO-INDEX:START -->` and `<!-- AUTO-INDEX:END -->` are regenerated
  by a hook — never edit them. Free-form notes go below the END marker.
- Every acceptance criterion gets an ID (`AC-1`, `AC-2`, …) so tests, tasks and reviews can cite it.
- After a batch of spec edits run `node scripts/spec.mjs lint` and fix every error.
