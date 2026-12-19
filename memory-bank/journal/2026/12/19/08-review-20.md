# 19/12/2026 · 08 · Review TASK-001-20

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên triển khai](07-text-filters.md)

## Kết quả

- **Vòng 1:** CHANGES NEEDED, 3 lỗi major. "Đừng nhớ" nhận nhầm câu ngược nghĩa, bỏ sót mật khẩu khi có từ chen giữa, bỏ sót chỉ dẫn "bỏ qua quy tắc khi…" và động từ Indonesia dạng "me-".
- **Vòng 2:** đã sửa cả ba, thêm 271 ca test. APPROVED, chỉ còn góp ý minor. Task chuyển `reviewed`.

- **Sau vòng 2:** người dùng duyệt thêm kho, danh bạ, gudang, kontak vào danh sách nơi lưu. Đã cập nhật Scope, mã và 22 ca test. "Hàng này không cần lưu kho" không còn bị coi là yêu cầu quên. Phần này chưa qua reviewer độc lập.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/core/injection.py`, `lavian-bot/src/lavian/memory/long_term/sensitive.py` | Sửa ba lỗi major và một số góp ý nhỏ |
| Sửa | `lavian-bot/tests/core/test_filters_static.py`, `lavian-bot/tests/core/data/*.json` (trừ `privileged_role.json`) | Thêm câu của reviewer và câu mới |
| Sửa | `spec/tasks/TASK-001-20.md`, `spec/SPEC.md` | Review log, ghi chú, trạng thái |
| Thêm | `memory-bank/journal/2026/12/19/08-review-20.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/19/README.md` | Bàn giao và tiến độ |

## Xác minh

- Reviewer chạy tại máy: 1510 test đạt, 80 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt. Regex chậm nhất 0,07 giây với 4.000 ký tự.
- **Chưa chạy:** CI, validate.

## Việc còn lại

- Góp ý minor: "sorry forget that", "aduh lupain aja", "bạn ơi quên điều này đi" chưa được nhận là yêu cầu quên. Một số báo nhầm ở bộ lọc injection. DESIGN-001 chưa liệt kê `normalize_leetspeak`.
