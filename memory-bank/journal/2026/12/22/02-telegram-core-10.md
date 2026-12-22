# 22/12/2026 · 02 · Hoàn thiện lõi Telegram TASK-001-10

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Lõi Telegram](../../../../features/REQ-001/telegram.md) · [Đặc tả](../../../../../spec/tasks/TASK-001-10.md)

## Mục tiêu và điểm xuất phát

Làm bước kế tiếp trong bàn giao. Bắt đầu từ `main` sạch (`dcdac9c`, PR #11 của TASK-001-09 đã merge), tạo nhánh `feat/task-001-10-telegram-core`. Phần lớn mã đã có từ `c5e6b82`, nên phiên này đối chiếu với spec, đóng khoảng trống và review độc lập.

## Kết quả

- Lỗi khi xử lý update nay được trả lời bằng `ai_busy` theo ngôn ngữ hiển thị thay vì im lặng, và luôn dừng chuỗi handler.
- Review phát hiện update của người bị khoá lọt tới handler nếu câu `ai_busy` gặp lỗi ngoài `TelegramError`. Đã sửa, có test.
- `typing_loop` từng chờ Telegram phản hồi rồi mới chạy phần trả lời. Nay chạy nền, lỗi của nó không đè lên kết quả bên trong.
- `update.rejected` được log trước khi trả lời. Callback quá hạn không còn làm mất thông báo hạn mức.
- `min_role` là vai trò tối thiểu theo thứ bậc. Tin dài được cắt sau câu hoặc từ thay vì giữa từ.
- Kế hoạch TEST-001-10 có 70 ca. TC-18 còn phần `/block` với cache thật cần PostgreSQL.
- Review vòng 1 APPROVED kèm 7 góp ý minor, đã sửa 6. Vòng 2 APPROVED. Task chuyển `reviewed`.

## Chờ người dùng quyết định

Khi Redis hoặc PostgreSQL hỏng, mỗi tin riêng nhận một `ai_busy`, kể cả của người lạ, không giới hạn tần suất. Đúng bảng lỗi của DESIGN-001 nhưng trái quy tắc giới hạn theo người dùng. Reviewer đề xuất giới hạn trong bộ nhớ tiến trình, mỗi Telegram ID một câu trong `FIXED_REPLY_THROTTLE_SECONDS`, làm trước TASK-001-14 và cập nhật DESIGN-001.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/bot/app.py`, `lavian-bot/src/lavian/bot/messages.py` | Error handler, dữ liệu riêng từng update |
| Sửa | `lavian-bot/src/lavian/bot/gates.py` | Log từ chối trước khi trả lời, callback quá hạn |
| Sửa | `lavian-bot/src/lavian/bot/commands.py`, `lavian-bot/src/lavian/bot/container.py` | Thứ bậc vai trò, kiểu `ExtractionQueue` |
| Sửa | `lavian-bot/src/lavian/bot/sender.py` | Cắt tin, báo đang soạn |
| Thêm | `lavian-bot/tests/bot/conftest.py`, `lavian-bot/tests/bot/test_app.py`, `lavian-bot/tests/bot/test_gate_blocking.py` | Test theo TEST-001-10 |
| Sửa | `lavian-bot/tests/bot/fakes.py`, `lavian-bot/tests/bot/test_container.py`, `lavian-bot/tests/bot/test_gates.py`, `lavian-bot/tests/bot/test_sender.py` | Mở rộng test, bot giả từ chối gọi mạng |
| Thêm | `spec/test-plans/TEST-001-10.md` | Kế hoạch test |
| Sửa | `spec/tasks/TASK-001-10.md`, `spec/SPEC.md` | Ghi chú, review log, trạng thái |
| Thêm | `memory-bank/journal/2026/12/22/02-telegram-core-10.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/features/REQ-001/telegram.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao và tiến độ |

## Xác minh và bàn giao

- Tại máy: pytest 2376 đạt, 100 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- Reviewer phá mã có chủ đích 15 cách ở vòng 2, test bắt được cả 15.
- Chưa chạy CI, chưa thử bot dev và Redis thật. Đã commit và mở PR từ nhánh của task.
- Tiếp theo: chờ CI chạy phần PostgreSQL, rồi `/validate TASK-001-10`.
