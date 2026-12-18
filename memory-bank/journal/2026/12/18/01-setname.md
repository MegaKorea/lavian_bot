# 18/12/2026 · 01 · Thêm /setname

Codex · [Nhật ký ngày](README.md) · [AC-29](../../../../features/REQ-001/setname.md) · TASK-001-06, 10, 13, 16, 21

**Tiếp nhận từ Claude Code.** REQ-001 đã mô tả AC-29. Schema nhân viên, cấu hình, logging và kiểu Lang đã có. Các package bot và identity mới có file khởi tạo. Bản ghi này được dựng lại từ thao tác trong cuộc trò chuyện, không dựa vào toàn bộ file untracked.

**Kết quả.** Admin có thể sửa tên từ chat riêng, tra cứu hồ sơ và kiểm tra lời chào. Xử lý trường hợp admin chưa có tên, quyền bị thu hồi trong khi cache còn cũ và lượt đọc song song ghi lại tên trước khi sửa.

## File thay đổi

Đường dẫn tính từ repo gốc. Chưa commit.

| Thao tác | File | Nội dung |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/identity/types.py` | Principal, quyền và lỗi nghiệp vụ |
| Thêm | `lavian-bot/src/lavian/identity/policy.py` | Quyền chat và quyền quản trị |
| Thêm | `lavian-bot/src/lavian/identity/repository.py` | Đọc hồ sơ cùng phòng ban |
| Thêm | `lavian-bot/src/lavian/identity/service.py` | Đăng ký chờ duyệt, bootstrap admin, đổi tên và quản lý cache |
| Thêm | `lavian-bot/src/lavian/i18n/catalog.py` | Văn bản cố định ba ngôn ngữ |
| Thêm | `lavian-bot/src/lavian/i18n/resolve.py` | Chọn ngôn ngữ hiển thị |
| Thêm | `lavian-bot/src/lavian/i18n/translate.py` | Tra bản dịch và lời chào khi thiếu tên |
| Thêm | `lavian-bot/src/lavian/bot/admin_parser.py` | Kiểm tra cú pháp và Telegram ID |
| Thêm | `lavian-bot/src/lavian/bot/app.py` | Điều hướng lệnh chat riêng và xử lý lỗi |
| Thêm | `lavian-bot/src/lavian/bot/commands.py` | Danh sách lệnh theo quyền |
| Thêm | `lavian-bot/src/lavian/bot/handlers/__init__.py` | Khởi tạo package handler |
| Thêm | `lavian-bot/src/lavian/bot/handlers/admin.py` | Xử lý /setname và /whois |
| Thêm | `lavian-bot/src/lavian/bot/runtime.py` | Khởi chạy polling và quản lý kết nối |
| Thêm | `lavian-bot/tests/test_setname.py` | Kiểm thử cú pháp, DB, quyền, cache, log và bộ xử lý Telegram |
| Sửa | `lavian-bot/README.md` | Hướng dẫn polling và chạy kiểm thử |

## Xác minh

Tại `lavian-bot/`, dùng Python 3.12 trong môi trường ảo, PostgreSQL 17 tạm, fakeredis và Telegram giả lập. PostgreSQL tạm đã dừng.

| Kiểm tra | Kết quả ghi nhận trong phiên |
|---|---|
| `python -m pytest -q tests/test_setname.py` với TEST_DATABASE_URL | 18 đạt, gồm 5 ca cần DB |
| `python -m pytest -q --tb=short` | 300 đạt, 1 thất bại và 1 lỗi dọn fixture cùng [LLM-001](../../../../issues/LLM-001.md) |
| Ruff và mypy trên phần mới | Đạt trong phạm vi kiểm tra. Toàn dự án còn [CHECKS-001](../../../../issues/CHECKS-001.md) |

**Tiếp theo** hoàn thiện duyệt tài khoản, tích hợp chat và nghiệm thu thực tế. Chưa chạy Telegram hoặc Redis thật.
