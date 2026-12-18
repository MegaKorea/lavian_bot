# CHECKS-001 · Kiểm tra tĩnh toàn dự án

**Mở** · 18/12/2026 · [Phiên phát hiện](../journal/2026/12/18/01-setname.md)

| Công cụ | Vị trí tại thời điểm phát hiện | Cảnh báo |
|---|---|---|
| Ruff SIM105 | db/engine.py (`lavian-bot/src/lavian/db/engine.py`) dòng 45 | Khối bắt lỗi chỉ có pass khi đọc URL. Khi sửa cần giữ cơ chế che mật khẩu. |
| Ruff ASYNC110 | test_litellm_gateway.py (`lavian-bot/tests/llm/test_litellm_gateway.py`) dòng 290 | Vòng chờ dùng asyncio.sleep. |
| mypy attr-defined | litellm_gateway.py (`lavian-bot/src/lavian/llm/litellm_gateway.py`) dòng 119 | LiteLLM không export tường minh Timeout theo mypy. |

Chạy lại `ruff check src tests` và `python -m mypy src` trong môi trường ảo ở `lavian-bot/`. Chưa sửa ba vị trí này trong phiên đổi tên.
