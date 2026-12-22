# 22/12/2026 · 05 · /new và chế độ polling (TASK-001-16)

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · Đặc tả [16](../../../../../spec/tasks/TASK-001-16.md)

## Mục tiêu và điểm xuất phát

Từ `main` sạch (`892accf`, PR #14 đã merge). `/start`, `/help`, lệnh lạ và `runtime.py` tối giản đã có sẵn. Người dùng chọn làm task 16 trước và để DevOps sau cùng.

## Kết quả

- Thêm `/new`. Hoàn thiện `lavian bot --polling`: mã thoát 0, 1, 2, 130 và luôn đóng kết nối đúng một lần.
- Bịt chỗ lộ token: thông báo `InvalidToken` của PTB chứa nguyên token và trước đây ra tới màn hình.
- Review vòng 1 CHANGES NEEDED: tin gửi trước `/new` có thể lọt vào cuộc trò chuyện mới. Đã sửa bằng mốc `message_id`, key Redis mới `sessnew:{employee_id}`. Vòng 2 APPROVED, chuyển `reviewed`.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/bot/handlers/basic.py`, `lavian-bot/src/lavian/bot/messages.py` | Lệnh `/new` |
| Sửa | `lavian-bot/src/lavian/bot/runtime.py`, `lavian-bot/README.md` | Chế độ polling, mã thoát, không lộ token |
| Sửa | `lavian-bot/src/lavian/memory/short_term.py`, `lavian-bot/src/lavian/bot/handlers/chat.py` | Tin cũ hơn `/new` không ghi vào phiên mới (ngoài Scope ban đầu) |
| Thêm | `lavian-bot/tests/bot/test_basic.py`, `lavian-bot/tests/bot/test_runtime.py` | Test của task |
| Sửa | `lavian-bot/tests/bot/test_chat.py`, `lavian-bot/tests/bot/test_gates.py`, `lavian-bot/tests/memory/test_short_term.py` | Test AC-7 và danh sách lệnh |
| Sửa | `spec/tasks/TASK-001-16.md`, `spec/SPEC.md` | Ghi chú, review log, trạng thái |
| Thêm | `memory-bank/journal/2026/12/22/05-basic-commands-16.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: pytest 2729 đạt, 114 bỏ qua, 3 xfail. Ruff, format, mypy đạt.
- **Chưa chạy:** Telegram thật, Redis thật, các ca PostgreSQL (gồm ca lưu mã ngôn ngữ của AC-20).
- Đã commit và mở PR từ nhánh `feat/task-001-16-basic-commands`.

## Việc còn lại

- Cập nhật DESIGN-001 và ADR-003 theo `sessnew:` trước khi chuyển `done`.
- Chạy thử polling với token bot dev.
- Người dùng quyết: "đừng nhớ" gửi sát trước hoặc sau `/new` được xác nhận nhưng không xoá lượt trước nếu lượt đó đã được trích xuất. Có từ trước task này.
- Tin gửi ngay sau `/new` mà được lưu trước khi `/new` tới Redis vẫn thấy ngữ cảnh cũ. Hiếm, reviewer chấp nhận.
