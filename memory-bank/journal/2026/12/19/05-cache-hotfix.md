# 19/12/2026 · 05 · Sửa hai lỗi đọc cache danh tính

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Review TASK-001-06](04-review-02-06.md)

## Kết quả

- **Cache thiếu khóa:** `Principal` có giá trị mặc định nên mục cache thiếu khóa vẫn được chấp nhận. Nay tập khóa phải khớp đủ các trường, nếu không thì đọc lại DB và ghi đè mục hỏng.
- **DB timeout:** `TimeoutError` từ DB bị ghi thành `identity.cache_error` và DB bị đọc hai lần. Nay lỗi được ném ngay sau một lần đọc, không ghi nhầm log.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/identity/service.py` | Sửa hai lỗi trên |
| Sửa | `lavian-bot/tests/identity/test_service.py` | 21 ca mới, không cần PostgreSQL |
| Sửa | `spec/HOTFIXES.md`, `spec/tasks/TASK-001-06.md` | Ghi vết hotfix |
| Thêm | `memory-bank/journal/2026/12/19/05-cache-hotfix.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/journal/2026/12/19/README.md` | Bàn giao |

## Xác minh

- Trước khi sửa, 8 ca mới thất bại đúng với hai lỗi. Sau khi sửa: 424 test đạt, 80 bỏ qua vì không có PostgreSQL. Ruff, format, mypy, spec lint đạt.
- Các ca mới cũng kiểm tra Redis lỗi ở `WATCH`, `GET`, `EXEC` và có log `identity.cache_error`, xử lý một góp ý về test của lượt review.
- **Chưa chạy:** CI với PostgreSQL cho thay đổi này, Redis thật. Thay đổi chưa được reviewer độc lập xem lại.

Còn bốn góp ý về test của TASK-001-06: log quản trị, TTL, `register_pending` với ACTIVE/BLOCKED, so sánh DB không đổi.
