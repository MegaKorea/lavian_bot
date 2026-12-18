# 18/12/2026 · 07 · TASK-001-06

Codex · [Nhật ký ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

Đã triển khai service duyệt, khóa, mở khóa, cập nhật hồ sơ, danh sách chờ và ngôn ngữ.

Khóa admin theo thứ tự ID để giữ admin hoạt động cuối cùng. Kiểm tra quyền từ DB, commit trước khi xóa cache và gọi hook. Trạng thái spec giữ nguyên do TASK-001-02 còn in-progress.

## File thay đổi

| Thao tác | File |
|---|---|
| Sửa | `lavian-bot/src/lavian/identity/repository.py` |
| Sửa | `lavian-bot/src/lavian/identity/service.py` |
| Sửa | `lavian-bot/src/lavian/identity/types.py` |
| Sửa | `lavian-bot/tests/conftest.py` |
| Thêm | `lavian-bot/tests/identity/test_service.py` |
| Sửa | `lavian-bot/tests/test_setname.py` |

Cập nhật thêm `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, bảng ngày và bản ghi này.

## Kiểm tra

349 test đạt với PostgreSQL 17 tạm và fakeredis, không chạy llm_eval. Gồm 40 lượt hạ quyền và khóa chéo. Ruff, format, mypy đạt. Chưa chạy Redis thật.

Nối các thao tác quản trị với Telegram ở TASK-001-13 và gắn SessionStore.reset.
