# 21/12/2026 · 05 · Validate TASK-001-07

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên review](04-review-07.md)

## Kết quả

- Reviewer soát luật bỏ xóa đến muộn và test hoàn tác: APPROVED, 4 góp ý minor. Đã sửa ba góp ý về câu chữ. Giữ nguyên repository giả trong unit test.
- Validator đối chiếu đủ tiêu chí của task. Task chuyển `done`.
- PR #7 đã merge vào `main`. PR #8 còn mở, CI đạt.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `spec/tasks/TASK-001-07.md`, `spec/SPEC.md` | Review vòng 2, kết quả validate, trạng thái |
| Sửa | `spec/adr/ADR-003.md`, `spec/test-plans/TEST-001-07.md` | Ghi rõ lệnh xóa của người dùng luôn có hiệu lực, thêm TC-49 và TC-50 |
| Thêm | `memory-bank/journal/2026/12/21/05-validate-07.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/21/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy: 1612 đạt, 97 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- CI (run 50727617306, commit `96a8364`): 1709 đạt, 3 xfail, không bỏ qua test nào. 17 test DB của task chỉ có bằng chứng từ CI.

## Việc còn lại

- TASK-001-08: chống ghi trùng khi worker chạy lại, giữ `MemoryWriteLock`, test ghi và cập nhật đồng thời.
- Chưa có test cho dọn hai người quá hạn cùng lúc và cho việc mã phân quyền không đọc ký ức.
