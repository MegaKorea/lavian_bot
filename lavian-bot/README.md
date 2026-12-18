# lavian-bot

Trợ lý AI nội bộ của công ty trên Telegram. Một package Python `lavian` chạy thành ba tiến trình:
`lavian api`, `lavian bot`, `lavian worker`.

## Cài đặt

Cần Python 3.12 và [uv](https://docs.astral.sh/uv/). Chạy trong thư mục `lavian-bot/`:

```powershell
uv sync
Copy-Item .env.example .env   # rồi thay các giá trị changeme
```

Mọi cấu hình đọc từ biến môi trường hoặc `.env` trong thư mục đang đứng; biến môi trường được ưu tiên.
Danh sách đầy đủ và giá trị mặc định nằm trong `.env.example`. Không commit `.env`.

## Hạ tầng dev (Docker Compose)

PostgreSQL 16 kèm pgvector (database `lavian` và `lavian_test`) và Redis 7, chỉ mở trên `127.0.0.1`.
Mật khẩu lấy từ `POSTGRES_PASSWORD` trong `.env` và phải trùng với mật khẩu trong `DATABASE_URL`.

```powershell
docker compose up -d --wait
docker compose down      # thêm -v để xoá cả dữ liệu
```

`lavian_test` chỉ được tạo khi volume còn trống. Redis cố ý không ghi dữ liệu xuống đĩa vì chứa nội dung chat.

## Chạy test

```powershell
uv run pytest -q -m "not db and not llm_eval"
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

Marker `db` cần PostgreSQL của Docker Compose, marker `llm_eval` gọi model thật và cần `LLM_API_KEY`.

## Chạy bot ở chế độ polling

Bản hiện tại hỗ trợ `/start`, `/help`, `/setname` và `/whois` trong chat riêng.
Đặt `TELEGRAM_BOT_TOKEN` và `ADMIN_TELEGRAM_IDS` trong `.env`, khởi động PostgreSQL và Redis, rồi chạy

```powershell
uv run alembic upgrade head
uv run lavian bot --polling
```

Admin có thể gửi `/setname 123456789; Nguyễn Văn An` rồi dùng `/whois 123456789` để kiểm tra.
Thay số trong ví dụ bằng Telegram ID của tài khoản đang hoạt động hoặc bị khóa.
Tên sau khi chuẩn hóa phải dài 1–128 ký tự và không chứa dấu chấm phẩy.
Admin có thể dùng ID của mình để đặt tên cho lần chào tiếp theo bằng `/start`.

Để chạy kiểm thử tích hợp, đặt `TEST_DATABASE_URL` thành URL `postgresql+asyncpg` của
database thử nghiệm rồi chạy `uv run pytest tests/test_setname.py`. Mỗi test tạo và xóa
một schema riêng, dùng Redis giả lập và không gửi tin nhắn đến Telegram.

## Chạy API webhook

_Chưa có — TASK-001-14._

## Chạy worker

_Chưa có — TASK-001-19._

## Chạy kiểm thử nghiệm thu

_Chưa có — TASK-001-15._

## Chạy LLM eval

_Chưa có — TASK-001-17._

## Chạy LLM eval đa ngôn ngữ

_Chưa có — TASK-001-23._
