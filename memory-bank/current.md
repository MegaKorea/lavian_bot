# Bàn giao · 28/12/2026

[Nhật ký ngày](journal/2026/12/28/README.md) · [Kiểm tra thật](journal/2026/12/24/06-req001-validation.md) · [Phiên gần nhất](journal/2026/12/28/01-req-002-code.md) · [REQ-001](requirements/REQ-001.md) · [REQ-002](requirements/REQ-002.md)

**REQ-002: 11/17 task xong**, các phần đọc, nạp, tìm, trả lời và worker đã có; dừng theo yêu cầu người dùng ngày 28/12. Tính năng mặc định tắt.

**REQ-001 chưa nghiệm thu.** 30/31 task hoàn thành. Chỉ TASK-001-23 còn ở trạng thái `reviewed`.

| Task | Kết quả và việc tiếp theo |
|---|---|
| 11, 16 | Người dùng xác nhận ba ngôn ngữ, câu nối tiếp, /start khi chưa duyệt. Menu Telegram đã đồng bộ sáu lệnh chung và 14 lệnh cho Admin. |
| 17 | Đạt 100/100 khi lấy kết quả mới nhất mỗi ca qua ba đợt, đã qua gate. |
| 23 | Viết tắt 34/36. Injection đạt 48/48 tự động trước khi sửa hướng dẫn viết tắt và mô tả công cụ. Người dùng hoãn bước đọc 63 lượt vì dự kiến làm CRM có xác thực riêng. Chưa kết luận AC-28. Khi tiếp tục, xem [hồ sơ phiên](journal/2026/12/24/08-live-eval.md), xóa bản tạm sau khi đọc. |

**Máy dev** — Không dùng Docker. Dùng Python trong lavian-bot/.venv. Giữ cấu hình cục bộ, không chép đè từ mẫu. Đã dừng bot, worker và Memurai tạm. Chỉ chạy migration trên database tạm của Supabase. Dùng Redis Cloud Free chung cho bot thử và Celery với URL giống hệt nhau. Không dùng dữ liệu thật vì kết nối không mã hóa. Không dùng /15 trên Cloud để chạy eval.

**Hạn mức** — DeepSeek V4.1 Flash 1214 qua Beeknoee đã hoạt động trở lại. Đã bật tùy chọn tắt suy luận trong cấu hình cục bộ. Kiểm tra hạn mức trước lần chạy mới.

**Bàn giao Git** — [Bảng commit theo task](journal/2026/12/18/05-task-commits.md) ghi lại lịch sử trước khi hợp nhất. PR #1, #2 và [#4](https://github.com/MegaKorea/lavian_bot/pull/4) đã merge. [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3) tích hợp mã nguồn và CI/CD. [PR #5](https://github.com/MegaKorea/lavian_bot/pull/5) [#6](https://github.com/MegaKorea/lavian_bot/pull/6) [#7](https://github.com/MegaKorea/lavian_bot/pull/7) [#8](https://github.com/MegaKorea/lavian_bot/pull/8) và [#9](https://github.com/MegaKorea/lavian_bot/pull/9) cũng đã merge. PR #10 (TASK-001-08), #11 (TASK-001-09) #12 (TASK-001-10) và #13 (TASK-001-25) đã merge. PR #14 (TASK-001-24, 19, 11) đã merge. [PR #15](https://github.com/MegaKorea/lavian_bot/pull/15) (TASK-001-16) và [PR #16](https://github.com/MegaKorea/lavian_bot/pull/16) (tám task còn lại, TASK-001-26, 27, 28) đã merge ngày 23/12/2026. `main` ở `e5d6a11`, [CI đạt](https://github.com/MegaKorea/lavian_bot/actions/runs/51251047666). PR #17 (bàn giao) cũng đã merge. [PR #18](https://github.com/MegaKorea/lavian_bot/pull/18) (TASK-001-21) đã merge. [PR #19](https://github.com/MegaKorea/lavian_bot/pull/19) (TASK-001-29) đã merge. TASK-001-30 vào `main` qua [PR #20](https://github.com/MegaKorea/lavian_bot/pull/20), CI đạt tại `93c7119`. TASK-001-31 cùng thay đổi của đợt chạy thật ngày 24/12 đã vào `main` qua [PR #22](https://github.com/MegaKorea/lavian_bot/pull/22). Việc mới tách nhánh từ `main`.

**Việc tiếp theo**

1. TASK-001-31 đã merge, nhưng chưa có ghi nhận review cho phần sửa sau lần duyệt ([phiên 09](journal/2026/12/24/09-pull-request-31.md)). Review phần đó, rồi chạy lại bộ injection trên prompt cuối, người đọc xác nhận AC-28.
2. [REQ-002](requirements/REQ-002.md) (hỏi đáp tài liệu công ty): làm TASK-002-07, rồi 14, 08, 11. TASK-002-12 viết dở ở worktree `task-002-12`, commit `5630a09`, chưa đẩy lên. TASK-002-13 cần dịch vụ thật và tốn phí, hỏi người dùng trước. Người dùng cho phép các task của REQ-002 tự commit, mở PR và merge khi review và CI đạt. Kiểm [PR #33](https://github.com/MegaKorea/lavian_bot/pull/33) (TASK-002-06) đã merge chưa trước khi bắt đầu.
3. Worktree `task-002-01` giữ `.venv` dùng để chạy test cho các worktree khác. Các worktree còn lại, trừ `task-002-12`, không còn việc dở.

**Chờ người dùng quyết** — ADR-001 tới ADR-014 vẫn ở trạng thái `proposed`.

**Việc cũ còn mở** — [Góp ý về test và DESIGN-001](journal/2026/12/19/04-review-02-06.md). Trước khi triển khai, thử worker nhiều tiến trình con, `celery beat` và soft limit trên Linux.

**Cần lưu ý**

- Chưa đặt `EMBEDDING_MODEL` ở môi trường thật trước khi xong TASK-002-14. Khi bật, beat và cả hai worker cần cùng giá trị.
- `LLM_MODEL` phải hỗ trợ gọi công cụ: mọi lượt chat đều kèm `set_reply_language` ([TASK-001-29](journal/2026/12/23/03-model-language-request-29.md)).
- [18 kiểm thử đổi tên đã đạt](journal/2026/12/18/01-setname.md). Chưa thử Telegram thật. [Timeout LiteLLM](issues/LLM-001.md) và [lỗi kiểm tra tĩnh](issues/CHECKS-001.md) đã được sửa ở `2e1d963`.
- Thao tác Git từ repo gốc. [GitHub Actions](../.github/workflows/ci-cd.yml) chạy CI trên PR và main, lưu wheel sau khi push lên main. Chưa triển khai bot lên máy chủ.
- Đã thử Telegram và model thật ngày 24/12, chưa nghiệm thu đủ. Group thuộc REQ-006.
