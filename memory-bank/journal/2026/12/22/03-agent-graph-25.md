# 22/12/2026 · 03 · Agent LangGraph TASK-001-25

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Đặc tả](../../../../../spec/tasks/TASK-001-25.md)

## Mục tiêu và điểm xuất phát

Tiếp tục REQ-001 từ `main` sạch (`bd8900e`, PR #12 đã merge, CI xanh). Validate TASK-001-10, rồi làm TASK-001-25 trên nhánh `feat/task-001-25-agent-graph`.

## Kết quả

- TASK-001-10 chuyển `done`. CI của `main` chạy 2476 test, không bỏ qua ca PostgreSQL nào.
- TASK-001-25 có `ToolRegistry`, graph và `AgentRunner`. Quyền dùng tool lấy từ `Principal`, lọc trước mỗi lần gọi model và kiểm lại khi chạy. Mọi câu trả lời đi qua guard.
- Tắt LangSmith khi chạy graph, để biến môi trường tracing không gửi hội thoại ra ngoài.
- Review vòng 1 APPROVED kèm 5 góp ý minor, đã sửa 3 (khai báo `langsmith`, log `agent.empty_reply`, siết test log). Phần sửa sau review chưa được review lại. Task chuyển `reviewed`.

## Cần giữ cho task sau

- TASK-001-11 phải `append` tin hiện tại vào phiên trước khi gọi `AgentRunner.run`. Runner không tự kiểm.
- Một lượt có thể gọi model 5 lần, mỗi lần tới 30 giây, trong khi `UserLock` hết hạn sau 60 giây. TASK-001-11 nên đặt thời hạn chung cho cả lượt.
- DESIGN-001 mô tả tool tự đăng ký khi import. Mã dùng registry truyền vào runner. Cần chốt trước epic đầu tiên có tool. ADR-005 vẫn `proposed` và liệt kê State khác mã.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/agent/graph.py`, `lavian-bot/src/lavian/agent/runner.py` | Graph và điểm gọi agent |
| Thêm | `lavian-bot/src/lavian/agent/tools/__init__.py`, `lavian-bot/src/lavian/agent/tools/registry.py` | Danh mục tool theo quyền |
| Thêm | `lavian-bot/tests/agent/test_registry.py`, `lavian-bot/tests/agent/test_runner.py` | Test theo đặc tả |
| Sửa | `lavian-bot/pyproject.toml`, `lavian-bot/uv.lock` | Khai báo `langsmith` |
| Sửa | `spec/tasks/TASK-001-10.md`, `spec/tasks/TASK-001-25.md`, `spec/SPEC.md` | Validation, ghi chú, review log, trạng thái |
| Thêm | `memory-bank/journal/2026/12/22/03-agent-graph-25.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao và tiến độ |

## Xác minh và bàn giao

- Tại máy: pytest 2425 đạt, 100 bỏ qua vì không có PostgreSQL, 3 xfail. Ruff, format, mypy, spec lint đạt.
- `uv.lock` sửa tay vì máy không có `uv`. CI sẽ kiểm bằng `uv sync --locked`.
- Chưa chạy với model thật. Test của runner dùng dịch vụ bộ nhớ giả. Đã commit và mở PR từ nhánh của task.
- Tiếp theo: chờ CI rồi validate TASK-001-25. Sau đó làm TASK-001-24 và TASK-001-19 để mở TASK-001-11.
