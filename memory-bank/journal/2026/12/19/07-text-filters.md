# 19/12/2026 · 07 · Triển khai bộ lọc văn bản đa ngôn ngữ

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [TASK-001-20](../../../../../spec/tasks/TASK-001-20.md)

## Kết quả

- TASK-001-20 chuyển `implemented`. Trước phiên này task chỉ có spec và test plan, chưa có mã.
- Có các hàm thuần cho vi/en/id: chuẩn hoá văn bản, phát hiện dữ liệu nhạy cảm, yêu cầu "đừng nhớ", dấu hiệu prompt injection, câu dạng chỉ dẫn và tự nhận vai trò. Chưa nối vào bot.
- Làm trên nhánh `feat/task-001-20-text-filters`, tách từ nhánh của PR #5. Chưa commit.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/core/text.py`, `lavian-bot/src/lavian/core/injection.py`, `lavian-bot/src/lavian/memory/long_term/sensitive.py` | Ba module bộ lọc |
| Thêm | `lavian-bot/tests/core/test_text.py`, `lavian-bot/tests/core/test_injection.py`, `lavian-bot/tests/core/test_filters_static.py`, `lavian-bot/tests/core/filter_cases.py`, `lavian-bot/tests/memory/test_sensitive.py` | Test và phần nạp bảng dữ liệu |
| Thêm | `lavian-bot/tests/core/data/*.json` | Sáu bảng ca dương tính, âm tính theo ngôn ngữ |
| Sửa | `spec/tasks/TASK-001-20.md`, `spec/SPEC.md` | Ghi chú triển khai, trạng thái |
| Thêm | `memory-bank/journal/2026/12/19/07-text-filters.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/19/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: 1239 test đạt, 80 bỏ qua vì không có PostgreSQL, 3 xfail (chữ Cyrillic giả dạng, TC-40 cho phép). Ruff, format, mypy, spec lint đạt.
- **Chưa chạy:** CI, review độc lập.

## Việc còn lại

- Review TASK-001-20. Cần xem kỹ hàm `normalize_leetspeak` thêm ngoài Scope và kích thước khoảng 630 dòng, vượt mốc 400.
- Giới hạn đã biết (nhận nhầm, bỏ sót) ghi trong Implementation notes của task. Cổng implement của TASK-001-07 đã mở.
