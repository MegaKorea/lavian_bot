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

Trong chat riêng, nhân viên gửi `/start` để đăng ký, `/help` để xem lệnh theo quyền và `/new` để bắt đầu cuộc trò chuyện mới.
Admin đang hoạt động nhận thông báo khi có yêu cầu mới.
Đặt `TELEGRAM_BOT_TOKEN` và `ADMIN_TELEGRAM_IDS` trong `.env`, khởi động PostgreSQL và Redis, rồi chạy

```powershell
uv run alembic upgrade head
uv run lavian bot --polling
```

Chế độ này dành cho môi trường dev: khi khởi động, bot xoá webhook đang đặt cho token, nên hãy dùng token của bot dev
và chỉ chạy một tiến trình cho mỗi token. Nhấn `Ctrl+C` để dừng. Mã thoát 2 là thiếu `--polling`, 1 là lỗi khi chạy
(xem dòng log `bot.failed`; token bị từ chối có `error_type` là `InvalidToken`), 130 là bị ngắt lúc khởi động hoặc dọn dẹp.

| Lệnh quản trị | Tác dụng |
|---|---|
| `/pending` | Xem tối đa 50 yêu cầu cũ nhất chưa duyệt |
| `/approve <tg_id>; <Họ tên>; <Bộ phận>; employee` | Kích hoạt tài khoản mới hoặc đang chờ duyệt và thông báo cho nhân viên |
| `/whois <tg_id>` | Xem họ tên, bộ phận, vai trò và trạng thái |
| `/setname <tg_id>; <Họ tên>` | Đổi họ tên |
| `/setdept <tg_id>; <Bộ phận>` | Đổi bộ phận |
| `/setrole <tg_id> manager` | Đổi vai trò |
| `/block <tg_id>` | Khóa tài khoản đang hoạt động và kết thúc phiên chat |
| `/unblock <tg_id>` | Mở khóa tài khoản và bắt đầu lại với phiên trống |

Thay `<tg_id>` bằng Telegram ID dạng số. Vai trò hợp lệ gồm `employee`, `manager`,
`director` và `admin`. Phải còn ít nhất một admin đang hoạt động.
Được phép sửa hồ sơ tài khoản đang hoạt động hoặc bị khóa. Bộ phận dài 1–100 ký tự.
Tên sau khi chuẩn hóa phải dài 1–128 ký tự và không chứa dấu chấm phẩy.
Admin có thể dùng ID của mình để đặt tên cho lần chào tiếp theo bằng `/start`.

Để chạy kiểm thử tích hợp, đặt `TEST_DATABASE_URL` thành URL `postgresql+asyncpg` của
database thử nghiệm rồi chạy `uv run pytest tests/identity tests/bot tests/test_setname.py`. Mỗi test tạo và xóa
một schema riêng, dùng Redis giả lập và không gửi tin nhắn đến Telegram.

## Chạy API webhook

_Chưa có — TASK-001-14._

## Chạy worker

Worker trích xuất bộ nhớ dài hạn sau mỗi lượt chat và xoá bộ nhớ của tài khoản bị khoá quá
`MEMORY_RETENTION_BLOCKED_DAYS` ngày (03:00 hằng ngày theo `TIMEZONE`). Cần PostgreSQL đã chạy migration, Redis và
các biến `LLM_*` trong `.env`. `MEMORY_EXTRACT_TIMEOUT_SECONDS` phải nhỏ hơn 60.

```powershell
uv run lavian worker
```

Tham số thêm được chuyển cho `celery worker`, trừ `-l`: mức log lấy từ `LOG_LEVEL`. Trên Windows, worker tự dùng
`--pool=solo` (mỗi lúc một task) và không nhận `-B`, nên lịch dọn dữ liệu chạy ở một tiến trình riêng:

```powershell
uv run celery -A lavian.worker.celery_app beat -s "$env:TEMP\lavian-beat"
```

Trên Linux khi phát triển, có thể chạy cả hai trong một lệnh: `uv run lavian worker -B -s /tmp/lavian-beat`.
Chỉ chạy một beat cho mỗi môi trường.

## Chạy kiểm thử nghiệm thu

_Chưa có — TASK-001-15._

## Chạy LLM eval

_Chưa có — TASK-001-17._

## Chạy LLM eval đa ngôn ngữ

_Chưa có — TASK-001-23._
