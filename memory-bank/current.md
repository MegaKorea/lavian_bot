# Bàn giao · 18/12/2026

[Nhật ký ngày](journal/2026/12/18/README.md) · [Phiên gần nhất](journal/2026/12/18/04-docs-pr.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao tài liệu** — Nhánh `codex/memory-bank-and-coding-standards` tập hợp Memory Bank và quy tắc chung trong AGENTS.md, CLAUDE.md. Các file đặc tả đang soạn và repo mã nguồn vẫn ở máy phát triển.

**Đang làm** — Nền tảng trợ lý Telegram trong chat riêng. Claude Code đã soạn REQ-001 và làm phần nền. Codex đã thêm [luồng đổi tên AC-29](features/REQ-001/setname.md) và thiết lập Memory Bank. Chưa nghiệm thu toàn REQ.

**Điểm tiếp tục đề xuất** — Hoàn thiện TASK-001-06 (`spec/tasks/TASK-001-06.md`) trước TASK-001-13 (`spec/tasks/TASK-001-13.md`). Hiện `/start` tạo hồ sơ chờ duyệt, nhưng admin chưa có `/approve`. Bắt đầu từ IdentityService (`lavian-bot/src/lavian/identity/service.py`), kiểm tra chuyển trạng thái và quyền, rồi nối handler. Giữ bộ test `/setname` khi thay đổi.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) còn mở.
- Repo con `lavian-bot/` chưa có commit tại thời điểm ghi. Nhiều file có sẵn đều hiện untracked. Đối chiếu nhật ký trước khi quy thay đổi cho một phiên.
- Bot mới xử lý một số lệnh. Hội thoại AI và bộ nhớ dài hạn chưa được tích hợp. Group thuộc REQ-006.
