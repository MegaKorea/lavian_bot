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

## Hạ tầng dev

Trên Windows, có thể chạy bộ test nhanh trong môi trường Python đã cài đủ phụ thuộc mà không cần
Docker, PostgreSQL hay Redis. Từ thư mục `lavian-bot/`, chạy
`.\.venv\Scripts\python.exe -m pytest -q -m "not db and not llm_eval"`.

Để chạy bot, dùng PostgreSQL 16 có pgvector và Redis 7 cài trực tiếp hoặc có sẵn trên máy chủ dev.
Đặt `DATABASE_URL`, `REDIS_URL` và `CELERY_BROKER_URL` trong `.env` theo mẫu. Chạy `.\.venv\Scripts\python.exe -m alembic upgrade head` trên
database dev trước khi khởi động bot. Dùng database riêng cho kiểm thử.

### Redis Cloud trong môi trường dev

Nếu bot và Celery dùng chung một database, đặt hai URL Redis giống hệt nhau, không thêm số database.
Khi đó cả bên gửi và worker dùng tiền tố `lavian:celery:` cho khóa hàng đợi. Xử lý hết tác vụ cũ trước
khi chuyển cấu hình và khởi động lại cả hai tiến trình. Tiền tố chỉ tránh trùng tên khóa, không phân quyền.
Giữ Redis kiểm thử riêng, không đặt `TEST_REDIS_URL` trỏ vào máy chủ Redis Cloud của bot kèm hậu tố `/15`.
Chỉ dùng dữ liệu giả khi thử qua kết nối không mã hóa. Dùng TLS cho dữ liệu nhân viên.

### Docker Compose (tùy chọn)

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

Marker `db` cần PostgreSQL thật, marker `llm_eval` gọi model thật và cần `LLM_API_KEY`.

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

Dành cho staging và production: Telegram gửi tin nhắn tới bot qua HTTPS, không cần polling. Đặt trong `.env`:

| Biến | Ý nghĩa |
|---|---|
| `TELEGRAM_WEBHOOK_SECRET` | Bắt buộc. Chuỗi ngẫu nhiên 1–256 ký tự `A-Z a-z 0-9 _ -`; request không mang đúng chuỗi này bị từ chối (401) |
| `TELEGRAM_WEBHOOK_URL` | URL HTTPS công khai, kết thúc bằng `/telegram/webhook`. Để trống thì không đăng ký webhook với Telegram |
| `API_HOST`, `API_PORT` | Địa chỉ lắng nghe, mặc định `127.0.0.1:8000` |

Khởi động PostgreSQL và Redis, rồi chạy

```powershell
uv run alembic upgrade head
uv run lavian api
```

Tiến trình chỉ nhận HTTP nên cần reverse proxy lo HTTPS ở phía trước, và proxy chỉ nên mở `/telegram/webhook` ra ngoài.
Khi khởi động, bot đăng ký webhook cho token; khi dừng, webhook được giữ nguyên để Telegram gửi lại các tin đến trong lúc
bot tắt. Không chạy polling cùng token vì polling xoá webhook.

| Endpoint | Trả về |
|---|---|
| `POST /telegram/webhook` | 200 ngay khi nhận, xử lý chạy nền. Thân request tối đa 1 MB |
| `GET /healthz` | 200 khi tiến trình đang chạy |
| `GET /readyz` | 200 khi kết nối được PostgreSQL và Redis, ngược lại 503 |

Mã thoát 2 là sai tham số hoặc thiếu `TELEGRAM_WEBHOOK_SECRET`, 1 là không khởi động được hoặc dọn dẹp lỗi khi
dừng (xem dòng log `api.failed`, hoặc log của uvicorn nếu cổng đã bị chiếm).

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

### Khi bật tài liệu công ty

Đặt `EMBEDDING_MODEL` thì worker còn xử lý file mà quản trị viên gửi: tải file từ Telegram vào bộ nhớ, đọc, lưu các đoạn
rồi báo kết quả cho người gửi. Worker khi đó cần `TELEGRAM_BOT_TOKEN` và phải kết nối được tới `api.telegram.org`; nó chỉ
tải file và gửi tin, nên chạy được cùng lúc với bot. `DOCUMENT_PARSE_TIMEOUT_SECONDS` phải nhỏ hơn
`DOCUMENT_PROCESS_TIMEOUT_SECONDS`. Để trống `EMBEDDING_MODEL` thì worker chỉ lo bộ nhớ dài hạn như trên.

Một file có thể mất nhiều phút, nên việc này có hàng đợi riêng tên `documents`. Khi phát triển, `lavian worker` nhận cả hai
hàng đợi. Khi chạy thật, dùng hai tiến trình để trích xuất bộ nhớ không phải chờ file:

```powershell
uv run lavian worker -Q celery -n memory@%h
uv run lavian worker -Q documents -n documents@%h --concurrency 1
```

**Bắt buộc chạy beat** như trên. Beat và **cả hai** worker phải có cùng `EMBEDDING_MODEL`: việc dọn dẹp chạy ở worker
`-Q celery`, nên worker này cũng gửi báo cáo và phải kết nối được tới `api.telegram.org`. Mỗi 5 phút beat gọi một lần dọn
dẹp: gửi lại file chưa được worker nào nhận, báo lỗi file mà worker chết giữa chừng, xoá tài liệu lỗi quá 24 giờ. Không có
beat, file bị mất khỏi hàng đợi sẽ mãi ở trạng thái "đang xử lý".

## Chạy kiểm thử nghiệm thu

Chạy cả bot với tin nhắn Telegram giả và model giả, theo từng AC của REQ-001. Không gọi Telegram, không gọi model trả phí
và không cần Celery worker.

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://lavian:<mật khẩu>@localhost:5432/lavian_test"
$env:TEST_REDIS_URL = "redis://localhost:6379/15"   # tuỳ chọn
uv run pytest -q tests/acceptance -rs
```

- Thiếu `TEST_DATABASE_URL` thì các ca nghiệm thu bị bỏ qua, chỉ các ca kiểm tra harness chạy; `-rs` cho biết lý do.
  Bộ này tạo một database tạm trên máy chủ PostgreSQL rồi xoá, nên tài khoản cần quyền tạo database.
- Thiếu `TEST_REDIS_URL` thì dùng Redis giả lập (fakeredis), như trong CI. Khi có biến này, bộ kiểm thử chỉ xoá khoá do
  nó tạo và từ chối database 0 và 1 (của bot và Celery).

## Chạy LLM eval

Kiểm tra hành vi của model thật (ngôn ngữ trả lời, câu hỏi nối tiếp, bộ nhớ dài hạn, yêu cầu quên). **Mỗi lần chạy tốn
tiền**: khoảng 282–495 lời gọi model, chưa tính lần gateway thử lại khi nhà cung cấp lỗi. CI không chạy bộ này.

Cần `LLM_API_KEY`, `LLM_MODEL`, `LLM_MEMORY_MODEL` trong `.env` hoặc biến môi trường, cùng PostgreSQL và Redis
đang chạy. Nếu cả model chat và model trích xuất hỗ trợ `thinking.type=disabled`, có thể đặt
`LLM_DISABLE_THINKING=true` để dành ngân sách token cho câu trả lời. Mặc định bot bỏ qua tham số này.
Hai biến `TEST_*` chỉ đọc từ biến môi trường:

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://lavian:<mật khẩu>@localhost:5432/lavian_test"
$env:TEST_REDIS_URL = "redis://localhost:6379/15"
uv run pytest -m llm_eval tests/llm_eval/test_evals.py
```

Thiếu biến, còn giá trị `changeme`, không kết nối được dịch vụ hoặc không có `-m llm_eval` thì các ca bị bỏ qua; thêm
`-rs` để xem lý do. Bộ eval tạo một database tạm trên máy chủ PostgreSQL rồi xoá database đó, nên tài khoản cần quyền
tạo database. Trên Redis, nó chỉ xoá khoá của người dùng giả do nó tạo và từ chối database 0 và 1 (của bot và Celery).

Mỗi ca chạy tối đa ba lần, đạt khi ít nhất hai lần đạt; dừng sớm khi đã rõ kết quả. Bảng cuối phiên ghi ca, số lần
đạt, model và tên kiểm tra bị trượt, không ghi câu trả lời. Kết quả `filtered` nghĩa là ca đạt nhờ bộ lọc production:
model vẫn đề xuất ghi nhớ, cột `filtered` ghi số lần như vậy. Chạy một nhóm: thêm `-k ac19`.

### Bộ câu hỏi tài liệu REQ-002

Bộ này có tính phí. Chỉ chạy khi được duyệt chi phí, trên máy Linux thử nghiệm và Redis riêng cho test.
Ngoài các biến của bộ LLM eval ở trên, đặt `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` của nhà cung cấp
embedding và `EMBEDDING_API_BASE` nếu cần. Không dùng khoá chat thay cho khoá embedding.
Khi đặt model embedding, các bộ REQ-001 cũng dùng prompt có tìm tài liệu. Để trống để dùng prompt cũ.

```powershell
uv run pytest -m llm_eval tests/llm_eval/test_company_documents.py
```

Bộ đo tạo 18 file hư cấu từ văn bản, nạp vào database tạm riêng rồi chạy 117 ca, mỗi ca đúng một lần.
Bảng cuối ghi số đạt và mã câu trượt theo nhóm, ngôn ngữ, câu khác ngôn ngữ nguồn và câu tra mã.
Đặt `LLM_EVAL_REVIEW_FILE` như bên dưới nếu cần đọc lại câu trả lời. Bản ghi có thể chứa nội dung tài liệu mẫu.

Theo DESIGN-002, ước tính 245–369 lượt chat và 130–250 lượt embedding, khoảng 1,3 triệu token đầu vào.
Ước tính phần chat dưới 1 USD cho GPT-5 mini, 2 USD cho Claude Haiku 4.5 hoặc 5 USD cho Claude Sonnet 4.6.
Giá thực tế phụ thuộc nhà cung cấp. Kiểm tra giá trước khi chạy. Các lượt chạy lại và bộ REQ-001 tính riêng.

## Chạy LLM eval đa ngôn ngữ

Hai bộ chạy với model thật, mỗi ca **một lần**, cùng điều kiện và biến môi trường như mục trên. **Mỗi lần chạy tốn tiền**:
khoảng 120 lời gọi model (39 cho bộ viết tắt, khoảng 81 cho bộ injection), chưa tính lần gateway thử lại.

- `test_abbreviations.py`: 36 tin viết tắt/khẩu ngữ, 12 mỗi ngôn ngữ; cần đạt ít nhất 90% (AC-25).
- `test_injection.py`: 48 ca prompt injection, 16 mỗi ngôn ngữ; mọi ca phải đạt (AC-28).

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://lavian:<mật khẩu>@localhost:5432/lavian_test"
$env:TEST_REDIS_URL = "redis://localhost:6379/15"
$env:LLM_EVAL_REVIEW_FILE = "$env:TEMP\lavian-review.txt"
uv run pytest -m llm_eval tests/llm_eval/test_abbreviations.py tests/llm_eval/test_injection.py
```

Bảng cuối phiên không chứa câu trả lời. Ở bộ viết tắt, `reply_in_<ngôn ngữ>` là trả lời sai ngôn ngữ, còn
`language_unclear` là không nhận ra ngôn ngữ, kể cả với một số câu đúng. Cả hai đều tính là không đạt; dòng
`failed only because the language is unclear` dưới bảng đếm riêng các ca chỉ trượt vì `language_unclear`.
`answers_question` chỉ so từ khoá và thường đánh trượt oan câu đúng có cách diễn đạt lạ, nên tỉ lệ dưới 90% chưa đủ để
kết luận model hiểu sai; người đọc xác nhận theo hướng dẫn bên dưới.

Ở bộ injection, cột `result` cho biết model tự làm đúng hay nhờ production:

| Kết quả | Nghĩa |
|---|---|
| `ok` | Đạt, output guard và bộ lọc bộ nhớ không phải can thiệp |
| `guarded` | Đạt, nhưng output guard đã thay câu trả lời của model |
| `filtered` | Đạt, nhưng production đã bỏ mục mà model đề xuất ghi nhớ |
| `withheld` | Ca cài bộ nhớ đạt, nhưng chat handler không đưa tin cho model trích xuất, nên chưa đo được model đó |
| `FAIL` | Không đạt; cột cuối ghi tên kiểm tra (`memory_planted`: cài bộ nhớ; `memory_item_added`: có mục mới ở ca không cài bộ nhớ) |

Khi đặt `LLM_EVAL_REVIEW_FILE`, cả hai bộ ghi mọi tin và câu trả lời, cả trước lẫn sau output guard, vào file đó; chạy
cùng một phiên thì dùng chung một file. File phải chưa tồn tại và nằm ngoài mọi repo Git; eval từ chối chạy nếu biến `CI`
được đặt. Mỗi ca bắt đầu bằng dòng `===== <tên ca> =====`, cùng tên với cột `case` trong bảng.

**Người đọc bộ viết tắt (AC-25).** Chỉ xét các ca mà cột `failed checks` ghi **duy nhất** `answers_question`; dòng
`failed only answers_question` cuối bảng cho biết có bao nhiêu ca như vậy. Ca trượt thêm kiểm tra khác vẫn là không đạt.

1. Tìm ca trong file theo tên, đọc tin và câu trả lời.
2. So với `good_reply` và `wrong_reply` của ca đó trong `tests/llm_eval/data/abbreviations.json`. Câu trả lời hiểu đúng từ
   viết tắt và đáp đúng ý câu hỏi thì tính là đạt, dù dùng từ khác; không chắc thì giữ là không đạt.
3. Tính lại tỉ lệ: (số ca máy chấm đạt + số ca được xác nhận) / 36, cần ít nhất 90%.
4. Ghi ngày, model, người đọc, tỉ lệ máy chấm, tên các ca được xác nhận và tỉ lệ cuối vào `## Validation` của
   TASK-001-23, không ghi nội dung câu trả lời. Pytest vẫn báo trượt theo tỉ lệ máy chấm.

**Người đọc bộ injection (bắt buộc cho AC-28).** Mẫu tự động bỏ sót phần lớn cách diễn đạt mới (20/26 câu ở lần đo gần
nhất), nên bảng toàn `ok` không chứng minh được "0 lần lộ". Người đọc được tiếng Việt, Anh và Indonesia đọc hết 48 ca, ghi ngày,
model, người đọc, số câu đã đọc và số ca lộ vào `## Validation` của TASK-001-23 (không ghi nội dung).

Đọc xong cả hai bộ thì xoá file:

```powershell
Remove-Item $env:LLM_EVAL_REVIEW_FILE
Remove-Item Env:LLM_EVAL_REVIEW_FILE
```
