# Bàn giao · 18/12/2026

[Nhật ký ngày](journal/2026/12/18/README.md) · [Phiên gần nhất](journal/2026/12/18/06-ci-delivery.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1 và #2 đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD.

**Đang làm** — Nền tảng trợ lý Telegram trong chat riêng. Claude Code đã soạn REQ-001 và làm phần nền. Codex đã thêm [luồng đổi tên AC-29](features/REQ-001/setname.md) và thiết lập Memory Bank. Chưa nghiệm thu toàn REQ.

**Điểm tiếp tục đề xuất** — Hoàn thiện TASK-001-06 (`spec/tasks/TASK-001-06.md`) trước TASK-001-13 (`spec/tasks/TASK-001-13.md`). Hiện `/start` tạo hồ sơ chờ duyệt, nhưng admin chưa có `/approve`. Bắt đầu từ IdentityService (`lavian-bot/src/lavian/identity/service.py`), kiểm tra chuyển trạng thái và quyền, rồi nối handler. Giữ bộ test `/setname` khi thay đổi.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Bot mới xử lý một số lệnh. Hội thoại AI và bộ nhớ dài hạn chưa được tích hợp. Group thuộc REQ-006.
