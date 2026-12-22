# Bàn giao · 22/12/2026

[Nhật ký ngày](journal/2026/12/22/README.md) · [Phiên gần nhất](journal/2026/12/22/07-deletion-race-26.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) #12 (TASK-001-10) và #13 (TASK-001-25) đã merge. PR #14 (TASK-001-24, 19, 11) đã merge. [PR #15](https://github.com/MegaKorea/lavian_bot/pull/15) (TASK-001-16) đã qua CI, chờ merge. Tám task còn lại và TASK-001-26 nằm trên nhánh `feat/task-001-13-remaining` tách từ PR #15, đã commit và mở PR riêng vào `main`, chờ CI. Merge PR #15 trước.

**Đang làm** — Mọi task của REQ-001 đã có mã. 11 task `done`: 03–10, 20, 24, 25. 15 task `reviewed`, còn thiếu bằng chứng để validate ([chi tiết phiên](journal/2026/12/22/06-remaining-tasks.md)):

| Task | Còn thiếu |
|---|---|
| 12, 13, 14, 15, 18, 22, 26 | CI chạy với mã mới (PostgreSQL) |
| 11, 16 | Chạy polling với token bot dev; 11 cần thêm model thật |
| 17, 23 | Chạy eval với model thật, có tính phí; 23 cần người đọc mọi câu trả lời của bộ injection |
| 21 | Người nói tiếng Indonesia rà bản dịch |
| 01, 02, 19 | Docker Compose |

**Điểm tiếp tục đề xuất** — Xem CI của PR mới (chạy PostgreSQL). [Lỗ hổng AC-13 đã sửa](journal/2026/12/22/07-deletion-race-26.md). Sau đó validate, DevOps sau cùng.

**Chờ người dùng quyết**

- "Đừng nhớ" khi đã hết hạn mức ngày: hiện bị từ chối trước khi quên ([chi tiết](journal/2026/12/22/04-chat-handler-11.md)). Sửa hai góp ý minor đầu của TASK-001-11 cùng lúc.
- "Đừng nhớ" gửi sát `/new` có thể được xác nhận dù lượt trước vẫn còn trong bộ nhớ dài hạn ([chi tiết](journal/2026/12/22/05-basic-commands-16.md)).
- Có lưu câu trả lời của bộ viết tắt để người đọc xem không ([Open questions](../spec/tasks/TASK-001-23.md)). Nên quyết trước khi chạy eval có tính phí.
- Worker có thử lại khi PostgreSQL hoặc Redis mất kết nối không. Hiện không, lượt đó mất phần cần nhớ.
- Thêm Redis vào CI. Hiện các ca Redis thật bị bỏ qua ở mọi nơi.
- [Giới hạn `ai_busy` khi hệ thống hỏng](journal/2026/12/22/02-telegram-core-10.md). Webhook không làm nặng thêm đáng kể.

**Việc cũ còn mở** — [Góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Hội thoại AI và bộ nhớ dài hạn đã nối trong mã, mới kiểm bằng dịch vụ giả. Group thuộc REQ-006.
