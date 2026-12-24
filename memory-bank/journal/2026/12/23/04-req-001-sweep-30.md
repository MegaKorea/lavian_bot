# 04 · Rà soát REQ-001 trước khi dừng chờ Docker TASK-001-30

[Mục lục ngày](README.md) · [Bàn giao](../../../../current.md) · [Đặc tả](../../../../../spec/tasks/TASK-001-30.md)

## Quyết định của người dùng

- Làm hết phần còn lại của REQ-001 trừ việc cần Docker, rồi bắt đầu REQ-002.
- Merge TASK-001-30 ngay khi review và CI đạt.
- Sau đó cho model cùng nhận ra yêu cầu "đừng nhớ", giữ mẫu hiện có làm lớp bảo vệ (TASK-001-31).

## Kết quả

Mười nhóm điểm còn mở của REQ-001 đã xử lý:

- **"Đừng nhớ":** nhận thêm nhiều cách nói; không còn nhầm với chuyện cất đồ, giấy tờ hay việc của bộ phận khác. Bỏ sót được coi là nặng hơn báo nhầm.
- **Khi hệ thống hỏng:** mỗi người nhận tối đa `RATE_LIMIT_PER_MINUTE` lời xin lỗi mỗi phút. Broker treo không chiếm thread của việc khác.
- **Khởi động:** cấu hình sai thì in tên biến, không in giá trị. Lỗi thoát ra ngoài được ghi log an toàn.
- **Eval:** bộ viết tắt cũng ghi file để người đọc xem lại (chốt câu hỏi mở của TASK-001-23).

| Loại | File |
|---|---|
| Mã | `memory/long_term/{sensitive,enqueue}.py`, `worker/{celery_app,queue}.py`, `core/{guards,logging}.py`, `bot/{app,container}.py`, `bot/handlers/{chat,memory}.py`, `cli.py`, `i18n/catalog.py`, `pyproject.toml`, `uv.lock`, `README.md` |
| Test | `tests/core/`, `tests/bot/`, `tests/worker/`, `tests/db/test_worker.py`, `tests/identity/`, `tests/acceptance/`, `tests/i18n/`, `tests/llm_eval/`, `tests/test_cli.py` |
| Đặc tả | TASK-001-30, DESIGN-001, ADR-005, câu hỏi mở ở TASK-001-07, 11, 12, 19, 23 |

## Kiểm tra

- Tại máy: pytest 5274 đạt, 253 bỏ qua (đa số vì không có PostgreSQL), 40 xfail. Ruff, mypy và spec lint đạt.
- Review độc lập: vòng 1 CHANGES NEEDED (hai lỗi major ở bộ nhận diện "đừng nhớ"), vòng 2 APPROVED. Hai góp ý nhỏ của vòng 2 đã sửa.
- CI tại `93c7119` ([run 51302987673](https://github.com/MegaKorea/lavian_bot/actions/runs/51302987673)): `verify` 5523 đạt, 4 bỏ qua; `compose` với PostgreSQL và Redis thật 198 đạt, không bỏ qua. `uv sync --locked` đạt.
- Validator: đạt, chuyển `done`.
- **Chưa chạy:** Telegram và model thật.

## Việc còn lại

- Mẫu viết tay vẫn có câu lọt; TASK-001-31 cho model cùng nhận ra.
- Giới hạn đã biết nằm ở Implementation notes của đặc tả.
