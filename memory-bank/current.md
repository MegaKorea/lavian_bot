# Bàn giao · 21/12/2026

[Nhật ký ngày](journal/2026/12/21/README.md) · [Phiên gần nhất](journal/2026/12/21/04-review-07.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) và [#6](https://github.com/MegaKorea/lavian_bot/pull/6) cũng đã merge, `main` ở máy chưa kéo về.

**Đang làm** — Đã nối đủ tám lệnh quản trị Telegram. Mã [TASK-001-10](features/REQ-001/telegram.md) đã commit, spec giữ `pending` vì các task phụ thuộc chưa qua cổng. [TASK-001-06](journal/2026/12/19/06-validate-06.md) và [TASK-001-20](journal/2026/12/21/01-validate-20.md) đã `done`. TASK-001-01 đến 05 đã qua review, chưa validate. Task 01 và 02 còn cần chạy Docker Compose khi validate.

**Điểm tiếp tục đề xuất** — [TASK-001-07](journal/2026/12/21/04-review-07.md) đã `reviewed` (nhánh `feat/task-001-07-long-term-memory`). Khi test DB đạt trên CI thì validate, soát luôn phần thêm sau review. Sau đó làm TASK-001-21. [Hotfix nơi lưu của bộ lọc "đừng nhớ"](journal/2026/12/21/02-storage-hotfix.md) nằm trong [PR #7](https://github.com/MegaKorea/lavian_bot/pull/7), CI đạt, chờ merge. Hai lỗi cache của TASK-001-06 [đã sửa](journal/2026/12/19/05-cache-hotfix.md) và đạt CI với PostgreSQL. Còn [góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Còn phải kiểm tra trên bot dev với Redis thật. Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Bot mới xử lý một số lệnh. Hội thoại AI và bộ nhớ dài hạn chưa được tích hợp. Group thuộc REQ-006.
