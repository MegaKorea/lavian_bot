# Bàn giao · 24/12/2026

[Nhật ký ngày](journal/2026/12/24/README.md) · [Phiên gần nhất](journal/2026/12/24/01-req-002-specs.md) · [REQ-001](requirements/REQ-001.md) · [REQ-002](requirements/REQ-002.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) #12 (TASK-001-10) và #13 (TASK-001-25) đã merge. PR #14 (TASK-001-24, 19, 11) đã merge. [PR #15](https://github.com/MegaKorea/lavian_bot/pull/15) (TASK-001-16) và [PR #16](https://github.com/MegaKorea/lavian_bot/pull/16) (tám task còn lại, TASK-001-26, 27, 28) đã merge ngày 23/12/2026. `main` ở `e5d6a11`, [CI đạt](https://github.com/MegaKorea/lavian_bot/actions/runs/51251047666). PR #17 (bàn giao) cũng đã merge. [PR #18](https://github.com/MegaKorea/lavian_bot/pull/18) (TASK-001-21) đã merge. [PR #19](https://github.com/MegaKorea/lavian_bot/pull/19) (TASK-001-29) đã merge. TASK-001-30 vào `main` qua [PR #20](https://github.com/MegaKorea/lavian_bot/pull/20), CI đạt tại `93c7119`. Việc mới tách nhánh từ `main`.

**Đang làm** — Mọi task của REQ-001 đã có mã. 26 trong 30 task `done`, 4 task `reviewed` còn thiếu bằng chứng ([validate](journal/2026/12/22/08-validate-compose.md), [27 và 28](journal/2026/12/23/01-forget-and-worker-retry.md), [21](journal/2026/12/23/02-indonesian-review-21.md), [29](journal/2026/12/23/03-model-language-request-29.md), [30](journal/2026/12/23/04-req-001-sweep-30.md)):

| Task | Còn thiếu |
|---|---|
| 11, 16 | Chạy polling với token bot dev; 11 cần thêm model thật |
| 17, 23 | Chạy eval với model thật, có tính phí (bộ của 17 nay khoảng 194–315 lượt gọi, vì có thêm ca đổi ngôn ngữ của 29); 23 cần người đọc mọi câu trả lời của bộ injection |

**Điểm tiếp tục đề xuất** — Ngày 23/12/2026 người dùng chốt để Docker lại sau, nên bốn task trên tạm dừng, đừng nhắc cài Docker lại khi chưa được hỏi. Từ ngày 24/12/2026, TASK-001-31 và các task của REQ-002 được tự commit, mở PR và merge khi review và CI đạt. Thứ tự đã chốt:

1. TASK-001-31: model cùng nhận ra yêu cầu "đừng nhớ" qua một công cụ dựng sẵn, giữ mẫu hiện có làm lớp bảo vệ.
2. [REQ-002](requirements/REQ-002.md) (hỏi đáp tài liệu công ty): REQ `confirmed`, DESIGN-002 `approved`, 17 task, chưa có mã. Bắt đầu với TASK-002-02 và 04. TASK-002-09 làm sau TASK-001-31 và cần người dùng trả lời một câu hỏi trước. Cài `uv` phải hỏi người dùng.
3. Khi có Docker: chạy polling và eval, xong thì validate REQ-001. DevOps sau cùng.

**Chờ người dùng quyết** — ADR-001 tới ADR-014 vẫn ở trạng thái `proposed`.

**Việc cũ còn mở** — [Góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Trước khi triển khai, thử worker nhiều tiến trình con, `celery beat` và soft limit trên Linux.

**Cần lưu ý**

- `LLM_MODEL` phải hỗ trợ gọi công cụ: mọi lượt chat đều kèm `set_reply_language` ([TASK-001-29](journal/2026/12/23/03-model-language-request-29.md)).
- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Hội thoại AI và bộ nhớ dài hạn đã nối trong mã, đã kiểm với PostgreSQL và Redis thật trên CI; Telegram và model mới dùng bản giả. Group thuộc REQ-006.
