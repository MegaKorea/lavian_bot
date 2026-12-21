# 21/12/2026 · 04 · Review TASK-001-07

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên triển khai](03-long-term-memory.md)

## Kết quả

- Reviewer độc lập kết luận APPROVED, 5 góp ý minor. Task chuyển `reviewed`.
- Đã sửa câu chữ DESIGN-001 và kế hoạch test, thêm một test kiểm tra hoàn tác khi một thao tác lỗi giữa chừng.
- Người dùng chốt: thao tác xóa do bot trích xuất từ lượt cũ đến muộn bị bỏ. Lệnh xóa do người dùng gọi luôn có hiệu lực. Hai phần thêm sau review này chưa qua reviewer.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/memory/long_term/repository.py`, `lavian-bot/src/lavian/memory/long_term/service.py` | Bỏ xóa đến muộn |
| Sửa | `lavian-bot/tests/db/test_long_term_memory.py`, `lavian-bot/tests/memory/test_long_term.py` | Test hoàn tác, test xóa đến muộn |
| Sửa | `spec/tasks/TASK-001-07.md`, `spec/design/DESIGN-001.md`, `spec/adr/ADR-003.md`, `spec/test-plans/TEST-001-07.md`, `spec/SPEC.md` | Review log, câu chữ, trạng thái |
| Thêm | `memory-bank/journal/2026/12/21/04-review-07.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/21/README.md` | Bàn giao và tiến độ |

## Xác minh

- Reviewer chạy tại máy: 1612 đạt, 95 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- **Chưa chạy:** 17 test DB của task, CI. Không được chuyển `done` trước khi CI chạy đủ các test này.

## Việc còn lại

- TASK-001-08: chống ghi trùng, test ghi đồng thời ở giới hạn số mục.
- Chưa có test cho dọn hai người quá hạn cùng lúc và cho việc mã phân quyền không đọc ký ức.
