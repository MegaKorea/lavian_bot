# 21/12/2026 · 07 · Trích xuất ký ức TASK-001-08

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

## Kết quả

- PR #9 (TASK-001-21) đã merge. CI đạt trên PR và trên `main`.
- Thêm `MemoryExtractor` và giao diện hàng đợi. Chưa nối vào bot, việc chạy nền thuộc TASK-001-19.
- Sửa ba lỗi có sẵn trong `snapshots.py`: khóa hết hạn che mất kết quả thật, ký tự surrogate lẻ làm hỏng `put`, nội dung chat lộ qua `repr` và lỗi kiểm tra dữ liệu.
- Reviewer độc lập kết luận APPROVED, 5 góp ý minor. Task chuyển `reviewed`.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/memory/long_term/extraction.py`, `lavian-bot/src/lavian/memory/long_term/enqueue.py` | Bộ trích xuất và giao diện hàng đợi |
| Sửa | `lavian-bot/src/lavian/memory/long_term/snapshots.py` | Ba lỗi nêu trên |
| Thêm | `lavian-bot/tests/memory/conftest.py`, `lavian-bot/tests/memory/test_snapshots.py`, `lavian-bot/tests/memory/test_extraction.py`, `lavian-bot/tests/memory/test_enqueue.py`, `lavian-bot/tests/db/test_memory_extraction.py` | Test của task |
| Thêm | `spec/test-plans/TEST-001-08.md` | Kế hoạch 57 ca |
| Sửa | `spec/tasks/TASK-001-08.md`, `spec/SPEC.md` | Ghi chú, review log, trạng thái |
| Thêm | `memory-bank/journal/2026/12/21/07-memory-extraction-08.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/21/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: 2009 đạt, 100 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- **Chưa chạy lúc ghi:** ba test DB mới, chờ CI.
- Chưa thử prompt với model thật (TASK-001-17, TASK-001-23).

## Việc còn lại

- Trước hoặc trong TASK-001-19: giới hạn thời gian của khối đang giữ `memlock` dưới 30 giây. Nếu DB treo lâu hơn, ký ức có thể được ghi lại sau khi người dùng đã yêu cầu quên.
- Prompt cần dặn model viết lại ký tự gốc, tránh lưu `R&D` thành dạng đã escape.
- Lỗi giữa lúc ghi xong và lúc xóa snapshot có thể làm lần chạy lại ghi trùng. Chưa có cơ chế chống trùng.
