# CLAUDE.md — LAVIAN-BOT agent-team

Đầu phiên đọc [bàn giao hiện tại](memory-bank/current.md). Cuối phiên có thay đổi hoặc phát hiện đáng lưu, cập nhật [Memory Bank](memory-bank/README.md) theo quy trình chung với Codex. Ghi riêng file đã sửa, kết quả kiểm tra và việc còn lại.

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

LAVIAN-BOT là **trợ lý AI nội bộ cho doanh nghiệp trên Telegram** (bot tạo qua BotFather). Người dùng là
nhân viên và quản lý của công ty, chat 1-1 với bot hoặc dùng bot trong các nhóm Telegram của công ty.
Mục tiêu: bot nhớ từng nhân viên (ngữ cảnh, sở thích, lịch sử làm việc), trả lời thông minh dựa trên tri thức
và dữ liệu nghiệp vụ của doanh nghiệp (có phân quyền), gửi báo cáo, giao và theo dõi công việc, và tương tác
trong nhóm. Lộ trình chia theo epic — xem `docs/ba/phan-tich-yeu-cau-tong-the.md`.
Công nghệ người dùng đã chọn (ràng buộc cho architect): python-telegram-bot, LangGraph, FastAPI, PostgreSQL +
SQLAlchemy, pgvector, Redis, Celery, LiteLLM.

**Tiers** (registry: `.claude/tiers.json` — single source of truth, managed by `node scripts/tier.mjs`):

| Tier | Path | Stack | Repo |
|------|------|-------|------|
| lavian-bot | `lavian-bot/` | python | local git repo (chưa có remote — khi có URL thì chuyển thành submodule) |

Available stack profiles: `.claude/stacks/*.md` (node-ts, python, go, react). Add a stack = add one file.

## Language
- Talk to the user in **Vietnamese**. Spec documents (`spec/**`) are written in Vietnamese; headings, IDs and frontmatter keys stay in English.

## Coding standards

- Viết **tất cả comment và docstring bằng tiếng Anh**, kể cả trong test và script. Dùng tiếng Anh cho tên biến, hàm, lớp, module và commit message. Chỉ thêm comment khi cần giải thích lý do, ràng buộc hoặc trường hợp đặc biệt.
- Đặt tên rõ nghĩa, giữ mỗi hàm tập trung vào một nhiệm vụ. Ưu tiên luồng xử lý dễ đọc, giảm lồng điều kiện, loại bỏ mã chết và tránh lặp logic. Chỉ tạo lớp trừu tượng khi có nhu cầu cụ thể.
- Chia thư mục theo chức năng và giữ ranh giới trách nhiệm rõ ràng. Trong `lavian-bot/src/lavian/`, đặt xử lý Telegram ở `bot/`, quy tắc nghiệp vụ trong service của từng module, truy vấn dữ liệu trong repository. Đặt test tương ứng trong `lavian-bot/tests/`. Tránh gom chức năng không liên quan vào một file tiện ích chung.
- Không hard-code token, mật khẩu, ID tài khoản, URL dịch vụ, đường dẫn máy cá nhân hay tham số thay đổi theo môi trường. Đọc qua `Settings` và biến môi trường. Khi thêm cấu hình, cập nhật `.env.example` bằng giá trị mẫu an toàn.
- Dùng hằng có tên hoặc enum cho quy tắc cố định và giá trị dùng chung. Đặt thông báo cho người dùng trong catalog `i18n/` và gọi qua `t()`. Tránh rải số và chuỗi khó hiểu trong logic.
- Kiểm tra đầu vào và quyền tại nơi thực thi nghiệp vụ. Xử lý lỗi cụ thể, không nuốt lỗi âm thầm, không ghi bí mật hay dữ liệu cá nhân vào log.
- Khi đổi hành vi, thêm hoặc cập nhật test cho luồng chính, trường hợp biên và lỗi. Chạy pytest, Ruff và mypy cho phần Python liên quan. Ghi rõ kết quả và phần chưa kiểm tra khi bàn giao.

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
