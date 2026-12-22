# Bàn giao · 22/12/2026

[Nhật ký ngày](journal/2026/12/22/README.md) · [Phiên gần nhất](journal/2026/12/22/03-agent-graph-25.md) · [REQ-001](requirements/REQ-001.md)

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) và #12 (TASK-001-10) đã merge. TASK-001-25 nằm trên nhánh `feat/task-001-25-agent-graph`, đã mở PR, chờ CI và merge.

**Đang làm** — Đã nối đủ tám lệnh quản trị Telegram. [TASK-001-06](journal/2026/12/19/06-validate-06.md), [TASK-001-07](journal/2026/12/21/05-validate-07.md), [TASK-001-10](journal/2026/12/22/03-agent-graph-25.md) và [TASK-001-20](journal/2026/12/21/01-validate-20.md) đã `done`. TASK-001-01 đến 05, [08](journal/2026/12/21/07-memory-extraction-08.md), [09](journal/2026/12/22/01-agent-prompt-09.md), [21](journal/2026/12/21/06-i18n-21.md) và [25](journal/2026/12/22/03-agent-graph-25.md) đã qua review, chưa validate. Task 21 cần người nói tiếng Indonesia rà bản dịch trước khi validate. Task 01 và 02 còn cần chạy Docker Compose khi validate.

**Điểm tiếp tục đề xuất** — Chờ CI của PR TASK-001-25 rồi validate. Sau đó làm TASK-001-24 và TASK-001-19 để mở TASK-001-11. Người dùng cần quyết [việc giới hạn `ai_busy` khi hệ thống hỏng](journal/2026/12/22/02-telegram-core-10.md) trước TASK-001-14. TASK-001-11 phải ghi tin hiện tại vào phiên trước khi gọi `AgentRunner.run` và đặt [thời hạn chung cho một lượt](journal/2026/12/22/03-agent-graph-25.md). TASK-001-19 phải giới hạn thời gian giữ `memlock` ([lý do](journal/2026/12/21/07-memory-extraction-08.md)). [Hotfix nơi lưu của bộ lọc "đừng nhớ"](journal/2026/12/21/02-storage-hotfix.md) đã merge. Hai lỗi cache của TASK-001-06 [đã sửa](journal/2026/12/19/05-cache-hotfix.md) và đạt CI với PostgreSQL. Còn [góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Còn phải kiểm tra trên bot dev với Redis thật. Chạy TC-37 của TASK-001-01 trên máy có Docker.

**Cần lưu ý**

- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram và Redis thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Bot mới xử lý một số lệnh. Hội thoại AI và bộ nhớ dài hạn chưa được tích hợp. Group thuộc REQ-006.
