# 2026-12-24 · 01 · Chạy dev không cần Docker

Codex · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

## Mục tiêu và kết quả

Người dùng quyết định bỏ Docker trên máy cá nhân vì thiếu tài nguyên. Codex kiểm tra cấu hình và test, sửa hướng dẫn để dùng Python trực tiếp và kết nối dịch vụ dev khi cần. Giữ CI và cấu hình Compose cho môi trường khác. Giữ phần sửa dở có trước, gồm thay đổi README liên quan TASK-001-31.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Lý do |
|---|---|---|
| Sửa | lavian-bot/README.md | Hướng dẫn chạy trực tiếp, bỏ bước Compose bắt buộc |
| Sửa | lavian-bot/tests/test_project.py | Đồng bộ tiêu đề README |
| Sửa | lavian-bot/pyproject.toml | Sửa mô tả marker db |
| Sửa | memory-bank/current.md, memory-bank/requirements/REQ-001.md | Ghi quyết định và tiến độ |
| Thêm | memory-bank/journal/2026/12/24/README.md, memory-bank/journal/2026/12/24/01-local-dev.md | Mục lục và nhật ký phiên |

## Xác minh và bàn giao

Chưa chạy PostgreSQL, Redis, polling hay eval thật. Các task 11, 16, 17, 23 vẫn cần kiểm chứng. Chưa commit.

Windows, Python 3.12.10 trong .venv. pytest -q -m "not db and not llm_eval" đạt 5495, 409 bỏ chọn, 40 xfailed, 5 cảnh báo. Ruff check tests/test_project.py, mypy src (77 file) và git diff --check đạt.
