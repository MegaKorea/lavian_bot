# 24/12/2026 · 09 · Đưa TASK-001-31 lên GitHub

Claude Code theo yêu cầu người dùng · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên trước](08-live-eval.md)

## Kết quả

Commit toàn bộ thay đổi của các phiên 01 đến 08 trên nhánh `feat/task-001-31-model-forget-request` thành ba commit (môi trường dev, TASK-001-31, tài liệu) và mở PR vào `main`. Không sửa mã trong phiên này.

Review độc lập của TASK-001-31 diễn ra ở [phiên 07](07-req001-followup.md). Các sửa đổi ở [phiên 08](08-live-eval.md) đến sau lần duyệt đó và chưa được review: `prompts.py`, `guard.py`, `forget_recent.py`, `reply_language.py` trong `lavian-bot/src/lavian/agent/`, `core/config.py`, `llm/litellm_gateway.py`.

## File thay đổi

| Đường dẫn từ gốc | Lý do |
|---|---|
| memory-bank/journal/2026/12/24/09-pull-request-31.md, memory-bank/journal/2026/12/24/README.md | Bản ghi và mục lục |
| memory-bank/current.md | Trạng thái Git, REQ-002 và việc tiếp theo |

## Xác minh

Windows, Python 3.12. Pytest không chọn db và llm_eval đạt 5519, 409 bỏ chọn, 40 xfailed. Ruff check và format đạt 189 file, mypy src đạt 77 file. Spec lint 0 lỗi, sáu cảnh báo cũ. Đối chiếu giá trị trong `.env` cục bộ với các file sắp commit, không thấy khóa, mật khẩu hay ID. Test cần PostgreSQL và Redis do CI chạy. Merge thử với nhánh REQ-002 không xung đột.
