# 21/12/2026 · 01 · Validate TASK-001-20

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên review](../19/08-review-20.md)

## Kết quả

- **TASK-001-20:** `done`. Phần phụ trách của AC-14, AC-22, AC-26, AC-27 có test đạt.
- **Nơi lưu thêm sau review vòng 2** (kho, danh bạ, gudang, kontak): validator độc lập đã thử câu riêng, không thấy lỗi trái Scope.
- **Khoảng hở chưa sửa:** "jangan disimpan di gudangnya", "di kontaknya", "di servernya" và "jangan disimpan dalam gudang" bị nhận nhầm là yêu cầu quên. Khi nối vào bot, lỗi này có thể xóa nhầm ký ức của lượt trước.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `spec/tasks/TASK-001-20.md` | Validation, trạng thái `done` |
| Sửa | `spec/SPEC.md` | Bảng sinh tự động |
| Thêm | `memory-bank/journal/2026/12/21/README.md`, `memory-bank/journal/2026/12/21/01-validate-20.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: 1532 test đạt, 80 bỏ qua vì không có PostgreSQL, 3 xfail (đồng hình Cyrillic, giới hạn đã biết). Ruff, format, mypy, spec lint đạt.
- CI trên `main` tại `b14c015` đạt ([50466102199](https://github.com/MegaKorea/lavian_bot/actions/runs/50466102199)).
- Các câu ví dụ trong Steps đều có trong bảng JSON hoặc file test.

## Việc còn lại

- Khoảng hở trên đã sửa ở [phiên 02](02-storage-hotfix.md).
- [Góp ý minor từ review](../19/08-review-20.md) vẫn mở.
