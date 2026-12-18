# LAVIAN-BOT — agent-team

Super-repo điều phối theo mô hình **agent-team**: mọi yêu cầu được phân loại và đi qua cùng một pipeline có cổng kiểm soát
`spec → design → implement → review → validate`, do Claude Code (agents + skills + hooks) vận hành, trạng thái nằm trong `spec/`.

## Bắt đầu nhanh (Windows)
```powershell
.\scripts\team.ps1 start                       # mở Claude + /start-session
node scripts/tier.mjs add lavian-core --stack node-ts --repo git@github.com:ORG/lavian-core.git
.\scripts\team.ps1 feature "mô tả tính năng"    # chạy cả pipeline
.\scripts\team.ps1 status                      # trạng thái spec + git từng tier
```
macOS/Linux/WSL: `make claude`, `make status`, `make sync`.

## Vòng làm việc hằng ngày
| Bạn nói / gõ | Điều gì xảy ra |
|---|---|
| "làm tính năng X" hoặc `/feature "X"` | spec-write → ⏸ bạn xác nhận REQ → architect → ⏸ bạn duyệt DESIGN → implement song song theo tier → review (tự sửa ≤2 vòng) → validate |
| "sửa lỗi nhỏ Y" hoặc `/hotfix "Y"` | sửa trực tiếp + test tái hiện lỗi + ghi 1 dòng vào `spec/HOTFIXES.md` |
| `/implement TASK-001-02`, `/review …`, `/validate …` | chạy từng bước riêng lẻ |
| `/end-session` | cập nhật spec + ghi `spec/SESSION.md` để phiên sau tiếp tục |

## Cấu trúc
```
CLAUDE.md                 routing protocol + gates + tổng quan (ngắn, luôn được nạp)
.claude/
  agents/                 6 subagent thật (spec-writer, architect, implementer, test-planner, reviewer[read-only], validator)
  skills/                 /feature /spec-write /architect /implement /test-plan /review /validate /hotfix /devops
  commands/               /start-session /end-session
  rules/                  luật git+tier, bảo mật bot, định dạng spec (spec rule chỉ nạp khi đụng spec/**)
  stacks/                 hồ sơ stack: node-ts, python, go, react (+ _TEMPLATE)
  hooks/                  session-start (bơm trạng thái), guard (chặn lệnh phá huỷ + luật vàng), spec-sync (tự cập nhật SPEC.md)
  tiers.json              registry các tier (submodule hoặc thư mục)
  settings.json           quyền allow/ask/deny + hooks + plugin
spec/                     SPEC.md (bảng tự sinh), SESSION.md, HOTFIXES.md, requirements/ design/ tasks/ test-plans/ adr/ _templates/
scripts/                  spec.mjs (engine), tier.mjs (submodule), team.ps1 (Windows)
docs/                     PRD/ ba/ Technical/ raw/
```

## Nâng cấp so với template gốc
| Template gốc | Phiên bản này | Lợi ích |
|---|---|---|
| Agent chỉ là file persona được skill đọc vào | **Subagent thật** (frontmatter `tools`, `model`) — reviewer chỉ đọc, test-planner/validator dùng `sonnet` | Context cô lập, review độc lập thật, rẻ hơn |
| 1 skill `implement-*`/`review-*` cho mỗi stack (12 skill) | **1 `/implement` + 1 `/review`** đọc stack từ `tiers.json` → `.claude/stacks/<stack>.md` | Thêm stack = thêm 1 file |
| Agent tự sửa bảng trong SPEC.md bằng tay | **SPEC.md tự sinh** từ frontmatter bởi hook sau mỗi lần sửa spec | Không bao giờ lệch |
| Cổng kiểm soát chỉ là lời dặn | `spec.mjs gate` + **state machine** cho status + `lint` tham chiếu chéo | Cổng được kiểm tra thật |
| Tự đặt ID bằng tay | `spec.mjs new …` cấp ID, chép template | Không trùng/nhảy số |
| Không có lối nhanh có dấu vết | `/hotfix` + `spec/HOTFIXES.md` | XS/S vẫn truy vết được |
| Chạy tuần tự từng bước | `/feature` điều phối toàn bộ, chỉ dừng ở 2 cổng người duyệt; implement **song song theo tier** | Ít thao tác hơn |
| `/start-session` phải gõ tay | Hook **SessionStart** bơm trạng thái + handoff (cả sau compact) | Luôn định hướng đúng |
| `--dangerously-skip-permissions` + deny theo prefix | allow/**ask**/deny + hook guard bắt cả `cd x && git reset --hard`, chặn code ngoài tier | An toàn hơn |
| Makefile + tmux (không chạy trên Windows) | `team.ps1` (Windows) + Makefile (POSIX) cùng gọi script Node | Đa nền tảng |
| Tên dự án rải trong từng agent (bẫy grep-replace) | Agent chỉ tham chiếu CLAUDE.md | Đổi dự án không cần sửa agent |
| Vendored skills + symlink (hỏng trên Windows) | Plugin marketplace (`enabledPlugins`) | Không symlink |

## Thêm tier
```powershell
node scripts/tier.mjs add lavian-core  --stack node-ts --repo git@github.com:ORG/lavian-core.git   # submodule
node scripts/tier.mjs add lavian-admin --stack react                                              # thư mục thường
```
Sau đó cập nhật bảng Tiers trong `CLAUDE.md`. Stack chưa có? Chép `.claude/stacks/_TEMPLATE.md`.

Nếu cần chạy dev server qua Claude, tạo `.claude/launch.json` (name / runtimeExecutable / runtimeArgs / port / cwd = thư mục tier).
