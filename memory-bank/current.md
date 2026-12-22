# Bàn giao · 22/12/2026

[Nhật ký ngày](journal/2026/12/22/README.md) · [Phiên gần nhất](journal/2026/12/22/05-basic-commands-16.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) #12 (TASK-001-10) và #13 (TASK-001-25) đã merge. PR #14 (TASK-001-24, 19, 11) đã merge. TASK-001-16 nằm trên nhánh `feat/task-001-16-basic-commands`, đã mở PR, chờ CI và merge.

**Đang làm** — Tin nhắn thường đã được nối tới AI qua [chat handler](journal/2026/12/22/04-chat-handler-11.md), chưa thử với Telegram, Redis và model thật. `done`: [TASK-001-06](journal/2026/12/19/06-validate-06.md), [07](journal/2026/12/21/05-validate-07.md), [10](journal/2026/12/22/03-agent-graph-25.md), [20](journal/2026/12/21/01-validate-20.md), [25](journal/2026/12/22/04-chat-handler-11.md). Đã review, chưa validate: 01 đến 05, [08](journal/2026/12/21/07-memory-extraction-08.md), [09](journal/2026/12/22/01-agent-prompt-09.md), [21](journal/2026/12/21/06-i18n-21.md), [11, 19, 24](journal/2026/12/22/04-chat-handler-11.md), [16](journal/2026/12/22/05-basic-commands-16.md). Task 21 cần người nói tiếng Indonesia rà bản dịch. Task 01, 02 và 19 cần chạy Docker Compose khi validate.

**Điểm tiếp tục đề xuất** — Chờ CI của PR TASK-001-16 rồi merge, thử polling trên bot dev. Sau đó làm TASK-001-13, 12, 22. Người dùng muốn để DevOps sau cùng. Sửa hai góp ý minor đầu của TASK-001-11 cùng lúc với quyết định về hạn mức.

**Chờ người dùng quyết**

- "Đừng nhớ" khi đã hết hạn mức ngày: hiện bị từ chối trước khi quên ([chi tiết](journal/2026/12/22/04-chat-handler-11.md)).
- Worker có thử lại khi PostgreSQL hoặc Redis mất kết nối không. Hiện không, lượt đó mất phần cần nhớ.
- Thêm Redis vào CI. Hiện các ca Redis thật bị bỏ qua ở mọi nơi.
- Cập nhật DESIGN-001 và ADR-003 theo cách ghi `dnr:` mới và key `sessnew:` của `/new`.
- "Đừng nhớ" gửi sát `/new` có thể được xác nhận dù lượt trước vẫn còn trong bộ nhớ dài hạn ([chi tiết](journal/2026/12/22/05-basic-commands-16.md)).
- [Giới hạn `ai_busy` khi hệ thống hỏng](journal/2026/12/22/02-telegram-core-10.md), trước TASK-001-14.

**Việc cũ còn mở** — [Góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Hội thoại AI và bộ nhớ dài hạn đã nối trong mã, mới kiểm bằng dịch vụ giả. Chưa có `/memory`, `/forget`, `/lang`. Group thuộc REQ-006.
