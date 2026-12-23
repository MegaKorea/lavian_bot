# Bàn giao · 23/12/2026

[Nhật ký ngày](journal/2026/12/23/README.md) · [Phiên gần nhất](journal/2026/12/23/01-forget-and-worker-retry.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) #12 (TASK-001-10) và #13 (TASK-001-25) đã merge. PR #14 (TASK-001-24, 19, 11) đã merge. [PR #15](https://github.com/MegaKorea/lavian_bot/pull/15) (TASK-001-16) đã qua CI, chờ merge. Tám task còn lại và TASK-001-26 nằm trên nhánh `feat/task-001-13-remaining` tách từ PR #15, đã commit trong [PR #16](https://github.com/MegaKorea/lavian_bot/pull/16), CI đạt tại `4c6dbca`. Merge PR #15 trước. TASK-001-27 và 28 đã đẩy lên cùng PR, chờ CI.

**Đang làm** — Mọi task của REQ-001 đã có mã. 21 task `done`, 7 task `reviewed` còn thiếu bằng chứng ([validate](journal/2026/12/22/08-validate-compose.md), [27 và 28](journal/2026/12/23/01-forget-and-worker-retry.md)):

| Task | Còn thiếu |
|---|---|
| 11, 16 | Chạy polling với token bot dev; 11 cần thêm model thật |
| 17, 23 | Chạy eval với model thật, có tính phí; 23 cần người đọc mọi câu trả lời của bộ injection |
| 21 | Người nói tiếng Indonesia điền `docs/ba/ra-ban-dich-indonesia.csv` |
| 27, 28 | CI đạt với PostgreSQL, Redis thật, rồi validate |

**Điểm tiếp tục đề xuất** — CI của PR #16 đạt thì validate 27 và 28. Cài Docker trên máy dev để chạy polling và eval. Merge PR #15 rồi PR #16. DevOps sau cùng.

**Chờ người dùng quyết**

- Có lưu câu trả lời của bộ viết tắt để người đọc xem không ([Open questions](../spec/tasks/TASK-001-23.md)). Nên quyết trước khi chạy eval có tính phí.
- [Giới hạn `ai_busy` khi hệ thống hỏng](journal/2026/12/22/02-telegram-core-10.md). Webhook không làm nặng thêm đáng kể.

**Việc cũ còn mở** — [Góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Hội thoại AI và bộ nhớ dài hạn đã nối trong mã, mới kiểm bằng dịch vụ giả. Group thuộc REQ-006.
