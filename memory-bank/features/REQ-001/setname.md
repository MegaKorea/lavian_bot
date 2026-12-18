# /setname · Đặt hoặc sửa họ tên

**Đã triển khai một phần AC-29** · [REQ-001](../../requirements/REQ-001.md) · [Nhật ký và danh sách file](../../journal/2026/12/18/01-setname.md)

Trong chat riêng, admin đang hoạt động gửi `/setname <tg_id>; <Họ tên>`. Admin có thể sửa chính mình hoặc hồ sơ ACTIVE và BLOCKED. Tài khoản PENDING phải được duyệt trước. Tên sau chuẩn hóa dài 1–128 ký tự.

## Luồng xử lý

1. Bộ xử lý Telegram (`lavian-bot/src/lavian/bot/app.py`) lọc chat riêng và kiểm tra quyền. Parser (`lavian-bot/src/lavian/bot/admin_parser.py`) kiểm tra ID và dấu phân cách.
2. IdentityService (`lavian-bot/src/lavian/identity/service.py`) kiểm tra lại quyền từ DB, khóa hàng theo thứ tự ID, chuẩn hóa tên và giữ nguyên vai trò, trạng thái, cờ chào.
3. Sau commit, service xóa cache nhận diện. WATCH ngăn lượt đọc đang chạy ghi đè lại tên cũ. TTL tối đa 60 giây. Log thao tác chỉ chứa ID.
4. Handler (`lavian-bot/src/lavian/bot/handlers/admin.py`) trả tên đã lưu. Lệnh `/whois` và lời chào `/start` dùng hồ sơ mới. Có văn bản Việt, Anh và Indonesia.

## Còn phải kiểm chứng

- Bộ test (`lavian-bot/tests/test_setname.py`) đạt 18/18 với PostgreSQL tạm, fakeredis và Telegram giả lập. Cần thử với Redis và bot dev thật.
- Khi có chat handler (`spec/tasks/TASK-001-11.md`), kiểm tra lời chào đầu tiên sau duyệt và tên hiển thị trong hội thoại.
- Bổ sung luồng nghiệm thu TASK-001-15 (`spec/tasks/TASK-001-15.md`) sau khi có các lệnh duyệt và khóa.
