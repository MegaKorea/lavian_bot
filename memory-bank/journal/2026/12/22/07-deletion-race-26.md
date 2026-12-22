# 22/12/2026 · 07 · Xoá bộ nhớ chặn cả lượt đang xử lý (TASK-001-26)

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · Đặc tả [26](../../../../../spec/tasks/TASK-001-26.md)

## Mục tiêu và điểm xuất phát

Tiếp [phiên 06](06-remaining-tasks.md), cùng nhánh `feat/task-001-13-remaining`, chưa commit. Người dùng yêu cầu sửa lỗ hổng AC-13.

## Kết quả

- Nguyên nhân: lượt đang trả lời hoặc đang chờ ghi snapshot sau khi `/memory` hoặc `/forget` đã xoá, nên worker vẫn ghi nhớ.
- Cách sửa: dấu xoá `memdel:{employee_id}`. Chat đọc dấu trước khi chờ khoá; lúc ghi snapshot mà dấu đã đổi thì bỏ qua.
- Bấm "Có" hai lần không còn báo sai "không xoá gì", nhờ key `forgetrun:{employee_id}:{nonce}` (24 giờ, chỉ ID và trạng thái).
- Reset phiên lỗi sau khi xoá: bấm lại vẫn reset được. Bấm nút của mục đã mất cũng bắt đầu lại phiên của người bấm.
- Review vòng 1 APPROVED, chuyển `reviewed`. DESIGN-001 và ADR-003 đã cập nhật.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `lavian-bot/src/lavian/memory/long_term/snapshots.py`, `lavian-bot/src/lavian/bot/handlers/chat.py`, `lavian-bot/src/lavian/bot/handlers/memory.py` | Dấu xoá, tiến độ `/forget` |
| Sửa | `lavian-bot/tests/bot/test_chat.py`, `lavian-bot/tests/bot/test_memory.py`, `lavian-bot/tests/memory/test_snapshots.py`, `lavian-bot/tests/acceptance/test_memory_flows.py` | Test tái hiện và chống lặp lại |
| Thêm | `spec/tasks/TASK-001-26.md`, `memory-bank/journal/2026/12/22/07-deletion-race-26.md` | Đặc tả, nhật ký |
| Sửa | `spec/design/DESIGN-001.md`, `spec/adr/ADR-003.md`, `spec/SPEC.md`, `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Thiết kế, bàn giao |

## Xác minh

- 13 ca tái hiện thất bại trên mã cũ, đạt sau khi sửa.
- Toàn bộ tại máy: pytest 4460 đạt, 237 bỏ qua, 40 xfail. Ruff, format, mypy, spec lint đạt. Sau đó sửa một góp ý nhỏ của review và chạy lại `tests/bot`, `tests/acceptance`.
- `tests/acceptance` chạy đủ trên bản SQLite tạm ngoài repo, không thay cho PostgreSQL. **Chưa chạy** PostgreSQL, Redis và Telegram thật.

## Việc còn lại

- Người dùng yêu cầu commit và mở PR cho cả phiên 06 và 07. Mã của 26 nằm chung commit với 12 và 22. Chờ CI chạy PostgreSQL.
- Tin chưa tới chat handler lúc xoá (gate, hàng đợi) vẫn có thể được ghi nhớ. Khoảng rất ngắn, reviewer chấp nhận.
- Hai góp ý về câu chữ chưa sửa, ở Review log của TASK-001-26.
