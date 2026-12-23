# 23/12/2026 · 01 · "Đừng nhớ" và worker thử lại (TASK-001-27, 28)

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · Đặc tả [27](../../../../../spec/tasks/TASK-001-27.md), [28](../../../../../spec/tasks/TASK-001-28.md)

## Mục tiêu và điểm xuất phát

Nhánh `feat/task-001-13-remaining` sạch tại `4c6dbca`, CI đạt cả hai job, PR #15 và #16 chờ merge. Người dùng chốt ba điểm đang chờ: "đừng nhớ" vẫn quên khi hết lượt ngày, "đừng nhớ" sát `/new` phải quên đúng, worker thử lại khi mất kết nối.

## Kết quả

- TASK-001-27: key Redis mới `lastturn:{employee_id}` (chỉ ID) ghi lượt gần nhất, `/new` không xoá. "Đừng nhớ" quên đúng lượt đó cả khi hết lượt ngày, không gọi AI, luôn có phản hồi. Sửa cùng hai góp ý minor đầu của TASK-001-11. Review vòng 2 APPROVED.
- TASK-001-28: mất kết nối PostgreSQL hoặc Redis thì thử lại tối đa 2 lần, cách 30 giây. Việc gửi lại chờ broker tới 12 giây. Lỗi Redis sau khi đã lưu không làm trích xuất hai lần. Task đã xong mà broker giao lại được nhận ra qua nguồn của mục nhớ. Review vòng 1 APPROVED.
- Chính sách thử lại của Celery không dùng được cho việc này: kombu dừng sau khoảng 4 giây dù đặt bao nhiêu lần, nên `worker/tasks.py` tự lặp.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/memory/short_term.py`, `lavian-bot/src/lavian/memory/long_term/forget.py`, `lavian-bot/src/lavian/bot/handlers/chat.py` | TASK-001-27 |
| Thêm | `lavian-bot/src/lavian/worker/errors.py`, `lavian-bot/tests/worker/test_errors.py`, `lavian-bot/tests/worker/test_connection_loss.py` | TASK-001-28: phân loại lỗi mất kết nối |
| Sửa | `lavian-bot/src/lavian/worker/tasks.py`, `lavian-bot/src/lavian/memory/long_term/extraction.py`, `lavian-bot/src/lavian/memory/long_term/snapshots.py` | TASK-001-28 |
| Sửa | `lavian-bot/tests/memory/test_short_term.py`, `lavian-bot/tests/memory/test_forget.py`, `lavian-bot/tests/bot/test_chat.py`, `lavian-bot/tests/acceptance/test_memory_flows.py`, `lavian-bot/tests/db/test_memory_forget.py`, `lavian-bot/tests/db/test_chat_handler.py` | Test của 27 |
| Sửa | `lavian-bot/tests/worker/conftest.py`, `lavian-bot/tests/worker/test_tasks.py`, `lavian-bot/tests/memory/test_extraction.py`, `lavian-bot/tests/memory/test_snapshots.py`, `lavian-bot/tests/db/test_worker.py` | Test của 28 |
| Thêm | `spec/tasks/TASK-001-27.md`, `spec/tasks/TASK-001-28.md`, `memory-bank/journal/2026/12/23/README.md`, `memory-bank/journal/2026/12/23/01-forget-and-worker-retry.md` | Đặc tả, nhật ký |
| Sửa | `spec/design/DESIGN-001.md`, `spec/adr/ADR-003.md`, `spec/SPEC.md`, `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md` | Thiết kế, bàn giao |

## Xác minh

- Toàn bộ tại máy: pytest 4654 đạt, 251 bỏ qua, 40 xfail. Ruff, format, mypy, spec lint đạt.
- `tests/acceptance` chạy đủ trên bản SQLite tạm ngoài repo, không thay cho PostgreSQL.
- Chạy `lavian worker` với Redis giả và cổng PostgreSQL đóng: thử lại 2 lần; broker mất 8 giây vẫn gửi được, mất 25 giây thì báo `failed`.
- CI tại `c1bd784` ([run 51246351789](https://github.com/MegaKorea/lavian_bot/actions/runs/51246351789)): `verify` với PostgreSQL 4901 đạt, 4 bỏ qua; `compose` với PostgreSQL và Redis thật 196 đạt, không bỏ qua. Ba ca mới của worker trên PostgreSQL đều chạy và đạt.
- Validator chạy lại toàn bộ tại máy, đối chiếu từng AC: 27 và 28 đạt, chuyển `done`.
- **Chưa chạy:** ngắt Redis thật giữa chừng (mới giả lập), worker nhiều tiến trình con, soft limit bằng signal thật trên Linux.

## Việc còn lại

- Người dùng yêu cầu merge: PR #15 (`7353ed0`) và PR #16 (`e5d6a11`) đã vào `main`, CI của `main` đạt.
- Năm task `reviewed` (11, 16, 17, 21, 23) chờ người dùng chuẩn bị, xem [bàn giao](../../../../current.md).
- Giới hạn đã chấp nhận nằm trong hai đặc tả. Đáng chú ý: Redis lưu được tin "đừng nhớ" nhưng mất phản hồi và lần thử lại cũng lỗi, thì gửi lại sẽ được xác nhận sai. Muốn hết phải ghi `dnr:` cùng giao dịch với tin.
