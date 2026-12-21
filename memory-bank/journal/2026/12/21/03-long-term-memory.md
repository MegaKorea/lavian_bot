# 21/12/2026 · 03 · Bộ nhớ dài hạn TASK-001-07

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

## Kết quả

- **TASK-001-07:** `implemented`. Có kiểu dữ liệu ba ngôn ngữ, repository theo chủ sở hữu, `apply_ops` lọc nội dung trước khi ghi, xóa theo lượt nguồn và dọn dữ liệu người bị khóa quá hạn.
- Bộ lọc chạy trên cả bản đầy đủ và bản đã cắt 300 ký tự, vì cắt chữ có thể che số thẻ hoặc tạo ra câu tự nhận vai trò.
- Người dùng chốt: bản cập nhật từ lượt cũ đến muộn bị bỏ, không ghi đè nội dung mới. Đã sửa Scope, DESIGN-001, ADR-003 và test.
- `MemoryService` nhận thêm `Settings` để đọc `MEMORY_MAX_ITEMS`.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/memory/long_term/types.py`, `lavian-bot/src/lavian/memory/long_term/repository.py` | Kiểu dữ liệu và truy vấn |
| Sửa | `lavian-bot/src/lavian/memory/long_term/service.py`, `lavian-bot/src/lavian/bot/container.py` | `apply_ops`, dọn dữ liệu, truyền cấu hình |
| Thêm | `lavian-bot/tests/memory/test_long_term.py`, `lavian-bot/tests/db/test_long_term_memory.py` | Test thuần và test DB |
| Thêm | `spec/test-plans/TEST-001-07.md` | Kế hoạch 48 ca |
| Sửa | `spec/tasks/TASK-001-07.md`, `spec/design/DESIGN-001.md`, `spec/adr/ADR-003.md`, `spec/SPEC.md` | Quy tắc cập nhật muộn, ghi chú, trạng thái |
| Thêm | `memory-bank/journal/2026/12/21/03-long-term-memory.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/21/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: 1612 đạt, 95 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- **Chưa chạy:** 15 test DB mới (cách ly chủ sở hữu, phân trang, xóa, gắn lại nguồn, dọn dữ liệu), CI, review.

## Việc còn lại

- TASK-001-08 cần chống ghi trùng khi worker chạy lại, giữ khóa ghi khi gọi `apply_ops` và giới hạn độ dài đầu ra của model.
