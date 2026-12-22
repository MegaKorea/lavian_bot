# 22/12/2026 · 01 · Prompt, ngữ cảnh và guard của agent TASK-001-09

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Đặc tả](../../../../../spec/tasks/TASK-001-09.md)

## Mục tiêu và điểm xuất phát

Làm TASK-001-09 theo đề xuất bàn giao 21/12. Bắt đầu từ `main` sạch (`97853a2`), tạo nhánh `feat/task-001-09-agent-prompt`. Phiên bắt đầu ngày 21/12 và kết thúc ngày 22/12, vì review bị gián đoạn do hết hạn mức sử dụng.

## Kết quả

- System prompt tiếng Anh có mã quy tắc `[LV-R1]`…`[LV-R9]`, bảng viết tắt AC-24, canary mỗi tiến trình, các khối hồ sơ, bộ nhớ và `<language_context>`.
- `build_messages` ghép system → khối bộ nhớ (role user, bản theo ngôn ngữ hiển thị) → lịch sử → tin hiện tại. Văn bản người dùng đi qua `neutralize_reserved_tags`.
- `guard_output` thay câu trả lời khi có canary, mã quy tắc, tên thẻ dữ liệu, hoặc trùng ≥ 80 ký tự với prompt ở một trong ba dạng chuẩn hoá.
- **Lệch so với chữ của spec:** `normalize_for_matching` biến "i g n o r e" thành "ignore" nhưng giữ dấu cách giữa từ trong prompt, nên so khớp đúng như spec không bắt được prompt bị giãn chữ. Guard so thêm hai dạng (bỏ mọi khoảng trắng; chỉ chữ và số). Review vòng 1 phát hiện bản đầu bỏ dạng có dấu cách nên câu chép nguyên văn 80–111 ký tự lọt; đã thêm lại dạng này.
- Review vòng 1 CHANGES NEEDED (1 major, 5 minor), vòng 2 APPROVED. Task chuyển `reviewed`.
- Lỗ và dương tính giả còn lại của guard ghi ở Implementation notes, để bộ eval TASK-001-23 đo.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/agent/prompts.py`, `lavian-bot/src/lavian/agent/context.py`, `lavian-bot/src/lavian/agent/guard.py` | Mã của task |
| Thêm | `lavian-bot/tests/agent/` (`__init__.py`, `factories.py`, `test_prompts.py`, `test_context.py`, `test_guard.py`, `test_dependencies.py`) | 198 test |
| Thêm | `spec/test-plans/TEST-001-09.md` | Kế hoạch 59 ca + 8 ca eval |
| Sửa | `spec/tasks/TASK-001-09.md`, `spec/SPEC.md` | Ghi chú, review log, trạng thái |
| Sửa | `spec/tasks/TASK-001-25.md` | Tiền điều kiện: phiên đã chứa tin hiện tại khi gọi `build_messages` |
| Thêm | `memory-bank/journal/2026/12/22/README.md`, `memory-bank/journal/2026/12/22/01-agent-prompt-09.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md` | Bàn giao và tiến độ |

## Xác minh và bàn giao

- Tại máy (`lavian-bot/.venv`, `uv` không có trên PATH): pytest 2207 đạt, 100 bỏ qua vì không có PostgreSQL, 3 xfail; `tests/agent` 198 đạt. Ruff, format, mypy, spec lint đạt.
- Reviewer chạy mutation test: 29/29 mutant bị bắt; 0/2627 cửa sổ 80 ký tự của prompt lọt guard.
- Chưa thử với model thật (TASK-001-17, TASK-001-23). Chưa commit, chưa có PR.
- Tiếp theo: commit và mở PR, rồi `/validate TASK-001-09` hoặc TASK-001-10.
