# 2026-12-24 · 02 · Redis Cloud Free

Codex theo câu hỏi người dùng · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

Đối chiếu `lavian-bot/.env.example` và `lavian-bot/tests/llm_eval/environment.py` với [giá](https://redis.io/pricing/) và [SELECT](https://redis.io/docs/latest/commands/select/). Free có một database 30 MB. Redis Cloud không hỗ trợ tách database bằng SELECT. Không dựa vào /0, /1, /15 để cô lập bot, Celery và eval. Chưa chọn dịch vụ. Cần xác minh cách cô lập trước khi chạy thật.

Chỉ thêm bản ghi này và sửa mục lục `memory-bank/journal/2026/12/24/README.md` cùng `memory-bank/current.md` để bàn giao. Không sửa mã, chưa chạy test hoặc đo tải trên cloud.
