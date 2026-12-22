# 22/12/2026 · 04 · Quên lượt trước, worker và chat handler (TASK-001-24, 19, 11)

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · Đặc tả [24](../../../../../spec/tasks/TASK-001-24.md), [19](../../../../../spec/tasks/TASK-001-19.md), [11](../../../../../spec/tasks/TASK-001-11.md)

## Mục tiêu và điểm xuất phát

Từ `main` sạch (`a57b85a`, PR #13 đã merge, CI xanh): validate TASK-001-25, rồi làm 24, 19, 11 để tin nhắn thường được AI trả lời.

## Kết quả

- TASK-001-25 chuyển `done`. CI của `main` chạy 2525 test, không bỏ qua ca nào.
- TASK-001-24: `PreviousTurnForgetter`. Review vòng 2 APPROVED, chuyển `reviewed`.
- TASK-001-19: worker Celery, hàng đợi chỉ chứa ID. Vòng 1 CHANGES NEEDED vì URL broker sai định dạng làm lộ một phần mật khẩu trong traceback. Đã sửa, vòng 2 APPROVED, chuyển `reviewed`.
- TASK-001-11: chat handler nối agent, "đừng nhớ" và hàng đợi vào Telegram. Review vòng 1 APPROVED, chuyển `reviewed`.
- Khối giữ `memlock` khi trích xuất nay giới hạn 20 giây (góp ý 1 của TASK-001-08). `COMMIT` đã gửi khi hết giờ vẫn có thể hoàn tất.

## Khác spec, cần cập nhật tài liệu nếu đồng ý

- `dnr:` được ghi ngay từ đầu, không chỉ khi hết giờ chờ khóa. DESIGN-001 và ADR-003 còn mô tả cách cũ. Bảng lỗi của DESIGN-001 cũng chưa có hậu tố RETRY khi "đừng nhớ" gặp lỗi hạ tầng.
- TASK-001-19 sửa `extraction.py`, file mà Scope ghi là không sửa.
- `mark_welcomed` chạy sau khi gửi. Phiên và snapshot không chứa lời chào và hậu tố.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/memory/long_term/forget.py`, `lavian-bot/tests/memory/test_forget.py`, `lavian-bot/tests/db/test_memory_forget.py` | TASK-001-24 |
| Thêm | `lavian-bot/src/lavian/worker/celery_app.py`, `lavian-bot/src/lavian/worker/tasks.py`, `lavian-bot/src/lavian/worker/queue.py`, `lavian-bot/tests/worker/`, `lavian-bot/tests/db/test_worker.py` | TASK-001-19 |
| Sửa | `lavian-bot/src/lavian/memory/long_term/extraction.py`, `lavian-bot/tests/memory/test_extraction.py`, `lavian-bot/README.md` | Giới hạn 20 giây, hướng dẫn chạy worker |
| Thêm | `lavian-bot/src/lavian/bot/handlers/chat.py`, `lavian-bot/src/lavian/worker/publisher.py`, `lavian-bot/tests/bot/test_chat.py`, `lavian-bot/tests/worker/test_publisher.py`, `lavian-bot/tests/db/test_chat_handler.py` | TASK-001-11 |
| Sửa | `lavian-bot/src/lavian/bot/container.py`, `lavian-bot/src/lavian/bot/messages.py`, `lavian-bot/tests/bot/fakes.py`, `lavian-bot/tests/bot/test_container.py`, `lavian-bot/.env.example` | Nối dây TASK-001-11 |
| Thêm | `spec/test-plans/TEST-001-11.md`, `spec/test-plans/TEST-001-19.md` | Kế hoạch 84 và 40 ca |
| Sửa | `spec/tasks/TASK-001-11.md`, `spec/tasks/TASK-001-19.md`, `spec/tasks/TASK-001-24.md`, `spec/tasks/TASK-001-25.md`, `spec/SPEC.md` | Ghi chú, review log, trạng thái |
| Thêm | `memory-bank/journal/2026/12/22/04-chat-handler-11.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: pytest 2664 đạt, 113 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- `lavian worker` trên Windows xử lý hai task liên tiếp với Redis giả và nội dung trống, chưa chạm DB hay model.
- **Chưa chạy:** CI của phần mới, Redis thật, Telegram thật, model thật, prefork trên Linux. CI chưa có Redis nên các ca Redis thật bị bỏ qua ở cả CI.
- Đã commit và mở PR từ nhánh `feat/task-001-11-chat-handler`.

## Việc còn lại

- Người dùng quyết: "đừng nhớ" khi đã hết hạn mức ngày (hiện bị từ chối trước khi quên), worker có thử lại khi DB/Redis mất kết nối không, có thêm Redis vào CI không.
- Còn nhận nhầm là "đừng nhớ": lemari, rak, tủ và câu công việc như "kế toán không cần lưu bản giấy nữa".
- Góp ý minor chưa sửa nằm trong review log của ba task. Nên sửa trước hai góp ý đầu của TASK-001-11 (thiếu hậu tố RETRY khi bước hạn mức lỗi, có thể gửi hai tin khi thông báo hạn mức treo).
