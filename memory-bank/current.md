# Bàn giao · 19/12/2026

[Nhật ký ngày](journal/2026/12/19/README.md) · [Phiên gần nhất](journal/2026/12/19/03-tasks-02-05.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1 và #2 đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD.

**Đang làm** — Đã nối đủ tám lệnh quản trị Telegram. Mã [TASK-001-10](features/REQ-001/telegram.md) đã commit, spec giữ `pending` vì các task phụ thuộc chưa qua cổng. TASK-001-01, 03, 04 và 05 đã qua review. Task 01 còn chờ chạy Docker Compose để validate. Task 02 chờ CI chạy test migration.

**Điểm tiếp tục đề xuất** — [PR #4](https://github.com/MegaKorea/lavian_bot/pull/4) đã mở, CI đạt 430 test gồm các test cần PostgreSQL. CI phải chạy lại với ảnh pgvector để xác nhận [TASK-001-02](journal/2026/12/19/03-tasks-02-05.md), sau đó review task này và chốt TASK-001-06. Còn phải kiểm tra trên bot dev với Redis thật. Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Bot mới xử lý một số lệnh. Hội thoại AI và bộ nhớ dài hạn chưa được tích hợp. Group thuộc REQ-006.
