# CLAUDE.md — LAVIAN-BOT agent-team

## ⚠️ Request Routing Protocol (READ THIS FIRST)

Classify EVERY request before acting. Start your reply with one routing line so the route is visible and auditable:

> `Route: <size> · <class> → <action>`   e.g. `Route: L · feature → /spec-write` or `Route: S · bugfix → /hotfix`

### Classification Rules
| If the request looks like...                              | Then do this                          | NEVER do this            |
|-----------------------------------------------------------|---------------------------------------|--------------------------|
| New feature, enhancement, or change request               | `/feature "<desc>"` (or `/spec-write`) | Jump to implementation   |
| Bug fix / hotfix **size M+** (multi-file, new API/state)  | `/spec-write` (1-paragraph brief)     | Jump to implementation   |
| Bug fix / hotfix **size XS or S** (≤3 files, no new API)  | `/hotfix "<desc>"`                    | Over-spec it             |
| "Implement TASK-XXX-YY" (task spec exists)                | `/implement TASK-XXX-YY`              | Skip the task spec       |
| "Review DESIGN-XXX" / "Review TASK-XXX-YY"                | `/review <ID>`                        | Review without the spec  |
| "Validate REQ-XXX" / "Validate TASK-XXX-YY"               | `/validate <ID>`                      | Say "done" without tests |
| CI/CD, Docker, deploy, infra                              | `/devops "<desc>"`                    | Touch prod without asking |
| Question / debugging / explanation                        | Answer directly                       | —                        |

### Task Sizing (size before routing)
| Size | Criteria                                             | Gate                                          |
|------|------------------------------------------------------|-----------------------------------------------|
| XS   | 1 file, <20 lines, no flow impact                    | None — `/hotfix`                              |
| S    | 1–3 files, simple logic, no new API/state            | None — `/hotfix`                              |
| M    | Multiple files, new state/API, needs a design choice | Spec required (short REQ ok) → design → impl |
| L    | New feature, cross-tier, UX/conversation flow        | Full gate: spec→design→impl→review→validate   |

### Gate Rules (enforced by `node scripts/spec.mjs gate <stage> <ID>`)
- **Gate 1 (Spec):** NO design without a REQ in status `confirmed` — only the user confirms.
- **Gate 2 (Design):** NO implementation without a DESIGN in status `approved` — only the user approves.
- **Gate 3 (Review):** NO validation without the `reviewer` subagent returning APPROVED.
- **Gate 4 (Validate):** NO `done` without passing tests run in this session.

If a gate check fails: STOP, tell the user which gate failed and what unblocks it. Never edit statuses to get past a gate.

---

## Project Overview

<!-- TODO(owner): 1 paragraph — LAVIAN-BOT là gì, cho ai, chạy trên kênh nào (Telegram/Zalo/Messenger/Web…), mục tiêu chính. -->
_Chưa mô tả. Nếu mục này vẫn là TODO, hỏi người dùng trước khi viết REQ đầu tiên._

**Tiers** (registry: `.claude/tiers.json` — single source of truth, managed by `node scripts/tier.mjs`):

| Tier | Path | Stack | Repo |
|------|------|-------|------|
| _(none yet — add with `node scripts/tier.mjs add <name> --stack <stack> [--repo <git-url>]`)_ | | | |

Available stack profiles: `.claude/stacks/*.md` (node-ts, python, go, react). Add a stack = add one file.

## Language
- Talk to the user in **Vietnamese**. Spec documents (`spec/**`) are written in Vietnamese; headings, IDs and frontmatter keys stay in English.
- Code, identifiers, comments, commit messages: **English**.

## Where things live (load on demand — don't read everything up front)
| Need | Read |
|------|------|
| Current state / next action | `node scripts/spec.mjs status` (also injected at session start) |
| Spec artifact formats | `spec/_templates/*.md` |
| Spec CLI (new IDs, status changes, gates, lint) | `node scripts/spec.mjs help` |
| Stack toolchain + checklists | `.claude/stacks/<stack>.md` |
| Role instructions | `.claude/agents/<role>.md` |
| House rules (git, security, spec) | `.claude/rules/*.md` (auto-loaded) |
| Product docs | `docs/` (PRD, ba, Technical, raw) |

## Spec engine essentials
- Never invent IDs or hand-edit `status:` — use `node scripts/spec.mjs new …` and `node scripts/spec.mjs set <ID> <status>`.
- `spec/SPEC.md` index tables are **generated** (between `AUTO-INDEX` markers) by a hook after every spec edit. Don't edit them by hand.
- ID scheme: `REQ-007` → `DESIGN-007` → `TASK-007-01..NN` → `TEST-007-01..NN`. ADRs have their own sequence.

## Commands
```powershell
.\scripts\team.ps1 start        # claude + /start-session
.\scripts\team.ps1 status       # spec status + lint
.\scripts\team.ps1 sync         # pull super-repo + all submodules (safe, ff-only)
node scripts/tier.mjs list      # registered tiers
```
