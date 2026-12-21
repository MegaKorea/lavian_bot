# 21/12/2026 · 02 · Sửa nơi lưu tiếng Indonesia

Claude Code · [Nhật ký ngày](README.md) · [Phiên validate](01-validate-20.md)

## Kết quả

- **Triệu chứng:** "jangan disimpan di gudangnya", "di kontaknya", "di servernya", "dalam gudang" bị nhận nhầm là yêu cầu quên.
- **Nguyên nhân:** mẫu nơi lưu đòi từ đứng trần và phải có "di" hoặc "ke" phía trước.
- **Cách sửa:** cho phép hậu tố -nya, -ku, -mu và "dalam/dlm" đứng một mình. "Jangan disimpan dalam memori" vẫn là yêu cầu quên.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/memory/long_term/sensitive.py` | Mẫu nơi lưu tiếng Indonesia |
| Sửa | `lavian-bot/tests/core/data/do_not_remember.json` | 14 ca `storage-3` |
| Sửa | `spec/tasks/TASK-001-20.md`, `spec/HOTFIXES.md` | Scope và nhật ký hotfix |
| Thêm | `memory-bank/journal/2026/12/21/02-storage-hotfix.md` | Nhật ký phiên |
| Sửa | `memory-bank/current.md`, `memory-bank/journal/2026/12/21/README.md`, `memory-bank/journal/2026/12/21/01-validate-20.md` | Bàn giao |

## Xác minh

- Trước khi sửa, 9 ca mới trượt. Sau khi sửa, toàn bộ test tại máy đạt: 1546 đạt, 80 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- **Chưa chạy:** CI, review độc lập.
