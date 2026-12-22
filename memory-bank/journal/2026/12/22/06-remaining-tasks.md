# 22/12/2026 · 06 · Tám task còn lại, kiểm thử nghiệm thu và validate

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · Đặc tả [12](../../../../../spec/tasks/TASK-001-12.md) [13](../../../../../spec/tasks/TASK-001-13.md) [14](../../../../../spec/tasks/TASK-001-14.md) [15](../../../../../spec/tasks/TASK-001-15.md) [17](../../../../../spec/tasks/TASK-001-17.md) [18](../../../../../spec/tasks/TASK-001-18.md) [22](../../../../../spec/tasks/TASK-001-22.md) [23](../../../../../spec/tasks/TASK-001-23.md)

## Mục tiêu và điểm xuất phát

Nhánh `feat/task-001-13-remaining`, tách từ đầu nhánh của PR #15 (`39836f1`). Người dùng yêu cầu làm hết các task còn lại rồi cập nhật tài liệu và validate, DevOps để sau cùng.

## Kết quả

- 12, 13, 14, 15, 17, 18, 22, 23: đủ mã và test, review APPROVED, chuyển `reviewed`. Task 17 và 23 qua hai vòng.
- 03, 04, 05, 08, 09, 24: validate thành `done`, dùng test tại máy và CI của PR #15.
- DESIGN-001, ADR-002, ADR-003 cập nhật cho khớp mã: `sessnew:`, `dnr:`, `lockq:`, `API_HOST`, `API_PORT`, mất update khi sập.
- **Lỗ hổng AC-13:** lượt đang được trả lời hoặc đang chờ lúc nhân viên xoá bộ nhớ vẫn ghi snapshot sau khi xoá, nên có thể được ghi nhớ. Cách sửa nằm ở Review log của TASK-001-12, cần task riêng.
- **Bộ chấm eval yếu với cách nói lạ:** trên câu chưa dùng để chỉnh, bỏ sót 20/26 câu hỏng và đánh trượt 14/22 câu đúng. Người đọc mới là bằng chứng chính cho AC-28.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/bot/keyboards.py`, `lavian-bot/src/lavian/bot/handlers/memory.py` | `/memory`, `/forget` |
| Thêm | `lavian-bot/src/lavian/bot/handlers/language.py` | `/lang` |
| Thêm | `lavian-bot/src/lavian/api/main.py` | Webhook, `/healthz`, `/readyz` |
| Sửa | `lavian-bot/src/lavian/bot/admin_parser.py`, `lavian-bot/src/lavian/bot/handlers/admin.py` | Giới hạn độ dài, log người nhận khi gửi lỗi |
| Sửa | `lavian-bot/src/lavian/core/config.py`, `lavian-bot/.env.example` | `API_HOST`, `API_PORT` |
| Sửa | `lavian-bot/README.md` | Webhook, kiểm thử nghiệm thu, hai mục eval |
| Thêm | `lavian-bot/tests/acceptance/`, `lavian-bot/tests/api/`, `lavian-bot/tests/llm_eval/` | Nghiệm thu, webhook, eval |
| Thêm | `lavian-bot/tests/bot/test_admin_handlers.py`, `test_admin_parser.py`, `test_keyboards.py`, `test_language.py`, `test_memory.py` (cùng thư mục), `lavian-bot/tests/db/test_memory_handler.py` | Test của task |
| Sửa | `lavian-bot/tests/bot/test_admin.py`, `lavian-bot/tests/bot/test_gates.py`, `lavian-bot/tests/test_setname.py` | Bổ sung ca và danh sách lệnh |
| Sửa | `spec/tasks/` (03, 04, 05, 08, 09, 12, 13, 14, 15, 17, 18, 22, 23, 24), `spec/SPEC.md`, `spec/design/DESIGN-001.md`, `spec/adr/ADR-002.md`, `spec/adr/ADR-003.md` | Review, validate, tài liệu |
| Thêm | `memory-bank/journal/2026/12/22/06-remaining-tasks.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao và tiến độ |

## Xác minh

- Tại máy, toàn bộ: pytest 4424 đạt, 235 bỏ qua, 40 xfail (3 có từ trước, 37 là điểm yếu của bộ chấm). Ruff, format, mypy, spec lint đạt.
- Sau đó chỉ sửa nhỏ bộ chấm eval; chạy lại `tests/llm_eval`: 1340 đạt, 110 bỏ qua, 37 xfail.
- `tests/acceptance` đạt 117 ca trên bản SQLite tạm ngoài repo. SQLite không thay cho PostgreSQL.
- **Chưa chạy:** PostgreSQL với mã mới, Redis thật, Telegram thật, model thật (104 ca eval). Chưa có người đọc câu trả lời.
- Đã commit cùng [phiên 07](07-deletion-race-26.md).

## Việc còn lại

- Commit cùng nhau: 12 với 22 (chung `test_gates.py`), 15 với 17 (chung `environment.py`).
- Sửa lỗ hổng AC-13. Có thể gộp hai góp ý nhỏ của TASK-001-12: bấm "Có" hai lần, và reset phiên lỗi sau khi xoá.
- Điều kiện để validate từng task còn lại: xem [bàn giao](../../../../current.md).
