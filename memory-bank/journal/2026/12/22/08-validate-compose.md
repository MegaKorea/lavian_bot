# 22/12/2026 · 08 · Validate 10 task và chạy Docker Compose trên CI

Claude Code · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

## Mục tiêu và điểm xuất phát

Tiếp [phiên 07](07-deletion-race-26.md). Người dùng yêu cầu commit, mở PR, rồi làm tiếp 15 task còn ở `reviewed`.

## Kết quả

- [PR #16](https://github.com/MegaKorea/lavian_bot/pull/16) chứa mọi việc của phiên 06 và 07.
- `done`: 12, 13, 14, 15, 18, 22, 26 (CI với PostgreSQL) và 01, 02, 19 (Docker Compose trên CI).
- Máy này không có Docker, nên thêm job `compose` vào CI: dựng `docker-compose.yml`, kiểm theo TC-37, chạy test với PostgreSQL và Redis thật.
- Test mới chạy lệnh `alembic` và tiến trình `lavian worker` xử lý hai task liên tiếp, model là bản giả tại chỗ.
- Validator chỉ ra ba điểm yếu của job và test này, đã sửa sau khi validate. Job và test chưa qua `reviewer`.
- Bảng 74 câu cho người rà bản tiếng Indonesia: `docs/ba/ra-ban-dich-indonesia.csv`.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Sửa | `.github/workflows/ci-cd.yml` | Job `compose` |
| Thêm | `lavian-bot/tests/db/test_commands.py` | Lệnh `alembic` và worker chạy bằng tiến trình thật |
| Thêm | `docs/ba/ra-ban-dich-indonesia.csv` | Bảng rà bản dịch cho TASK-001-21 |
| Sửa | `spec/tasks/TASK-001-{01,02,12,13,14,15,18,19,22,26}.md`, `spec/SPEC.md`, `spec/test-plans/TEST-001-19.md` | Bằng chứng validate, trạng thái |
| Thêm | `memory-bank/journal/2026/12/22/08-validate-compose.md` | Nhật ký |
| Sửa | `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/journal/2026/12/22/README.md` | Bàn giao |

## Xác minh

- CI run 51018125837 (`6786dd7`): 4694 đạt, 3 bỏ qua, 40 xfail.
- CI run 51019357348 (`eb591b9`): `verify` 4695 đạt; `compose` 184 đạt, không bỏ qua ca nào.
- Bản sửa sau validate mới chạy tĩnh tại máy, chờ CI. **Chưa chạy** Telegram thật và model thật.

## Việc còn lại

- 11, 16: chạy polling với token bot dev; 11 cần thêm model thật. 17, 23: eval có tính phí. Cả bốn cần PostgreSQL và Redis, tức Docker trên máy chạy.
- 21: người nói tiếng Indonesia điền bảng rà.
- Trước khi lên production nên thử worker với nhiều tiến trình con, `celery beat` thật và giới hạn thời gian mềm trên Linux. Không thuộc DoD.
