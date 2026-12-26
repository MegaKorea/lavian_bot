# LAVIAN-BOT — Living Spec

Single source of truth for what is planned, in progress and true. The tables below are generated from the
frontmatter of every file in `spec/` by `node scripts/spec.mjs index` (run automatically after each spec edit).

<!-- AUTO-INDEX:START -->
_Generated 2026-12-26 — do not edit between the markers._

### Requirements
| ID | Title | Size | Status | Tasks done |
|---|---|---|---|---|
| [REQ-001](requirements/REQ-001.md) | Nền tảng trợ lý hội thoại: nhận diện nhân viên và bộ nhớ | L | `confirmed` | 30/31 |
| [REQ-002](requirements/REQ-002.md) | Hỏi đáp tài liệu công ty có trích nguồn | L | `confirmed` | 0/17 |

### Designs
| ID | REQ | Status |
|---|---|---|
| [DESIGN-001](design/DESIGN-001.md) | REQ-001 | `approved` |
| [DESIGN-002](design/DESIGN-002.md) | REQ-002 | `approved` |

### Tasks
| ID | Title | Target | Size | Depends | Status |
|---|---|---|---|---|---|
| [TASK-001-01](tasks/TASK-001-01.md) | Scaffold dự án: pyproject, cấu trúc package, config, logging, docker compose, test harness | lavian-bot | M | — | `done` |
| [TASK-001-02](tasks/TASK-001-02.md) | Nền tảng DB: SQLAlchemy async, Alembic, migration schema REQ-001 | lavian-bot | S | TASK-001-01 | `done` |
| [TASK-001-03](tasks/TASK-001-03.md) | Cổng gọi LLM qua LiteLLM (timeout, lỗi, fake cho test) | lavian-bot | S | TASK-001-01 | `done` |
| [TASK-001-04](tasks/TASK-001-04.md) | Session store ngắn hạn trong Redis (TTL 30 phút, /new) | lavian-bot | S | TASK-001-01 | `done` |
| [TASK-001-05](tasks/TASK-001-05.md) | Redis guards: rate limit, chống trùng update, khoá theo người dùng, throttle người lạ | lavian-bot | S | TASK-001-01 | `done` |
| [TASK-001-06](tasks/TASK-001-06.md) | Identity & permission service (Principal, duyệt/khoá/vai trò, cache) | lavian-bot | M | TASK-001-02 | `done` |
| [TASK-001-07](tasks/TASK-001-07.md) | Bộ nhớ dài hạn: repository theo chủ sở hữu và bộ lọc dữ liệu nhạy cảm | lavian-bot | M | TASK-001-02, TASK-001-20 | `done` |
| [TASK-001-08](tasks/TASK-001-08.md) | Lõi trích xuất bộ nhớ: snapshot theo lượt, memlock, MemoryExtractor | lavian-bot | M | TASK-001-03, TASK-001-07 | `done` |
| [TASK-001-09](tasks/TASK-001-09.md) | Agent: system prompt, context builder, output guard | lavian-bot | M | TASK-001-03, TASK-001-04, TASK-001-06, TASK-001-07, TASK-001-20, TASK-001-21 | `done` |
| [TASK-001-10](tasks/TASK-001-10.md) | Telegram adapter lõi: container, Application, chuỗi gate, văn bản cố định | lavian-bot | M | TASK-001-04, TASK-001-05, TASK-001-06, TASK-001-07, TASK-001-08, TASK-001-21 | `done` |
| [TASK-001-11](tasks/TASK-001-11.md) | Chat handler: chỉ báo đang soạn, gọi agent, xử lý lỗi/timeout, enqueue trích xuất | lavian-bot | M | TASK-001-09, TASK-001-10, TASK-001-19, TASK-001-20, TASK-001-21, TASK-001-24, TASK-001-25 | `done` |
| [TASK-001-12](tasks/TASK-001-12.md) | Lệnh bộ nhớ /memory và /forget với inline keyboard | lavian-bot | S | TASK-001-10, TASK-001-21 | `done` |
| [TASK-001-13](tasks/TASK-001-13.md) | Lệnh quản trị Telegram: /pending /approve /block /unblock /setrole /setdept /setname /whois | lavian-bot | M | TASK-001-06, TASK-001-10, TASK-001-16, TASK-001-21 | `done` |
| [TASK-001-14](tasks/TASK-001-14.md) | FastAPI webhook ingress và health check | lavian-bot | S | TASK-001-10 | `done` |
| [TASK-001-15](tasks/TASK-001-15.md) | Bộ kiểm thử nghiệm thu end-to-end (FakeLLM, chạy trong CI) | lavian-bot | M | TASK-001-11, TASK-001-13, TASK-001-14, TASK-001-16, TASK-001-22 | `done` |
| [TASK-001-16](tasks/TASK-001-16.md) | Lệnh cơ bản /start /help /new, lệnh không tồn tại và chế độ polling | lavian-bot | S | TASK-001-10, TASK-001-21 | `done` |
| [TASK-001-17](tasks/TASK-001-17.md) | Bộ LLM eval opt-in với model thật cho các AC phụ thuộc hành vi model | lavian-bot | M | TASK-001-08, TASK-001-11, TASK-001-21, TASK-001-25 | `done` |
| [TASK-001-18](tasks/TASK-001-18.md) | Bộ kiểm thử nghiệm thu end-to-end cho bộ nhớ dài hạn (FakeLLM, chạy trong CI) | lavian-bot | M | TASK-001-12, TASK-001-15 | `done` |
| [TASK-001-19](tasks/TASK-001-19.md) | Celery worker: app, task trích xuất/purge, event loop bền mỗi process | lavian-bot | M | TASK-001-08 | `done` |
| [TASK-001-20](tasks/TASK-001-20.md) | Bộ lọc văn bản đa ngôn ngữ: chuẩn hoá, dữ liệu nhạy cảm, 'đừng nhớ', dấu hiệu prompt injection | lavian-bot | M | TASK-001-01 | `done` |
| [TASK-001-21](tasks/TASK-001-21.md) | i18n: catalog văn bản cố định vi/en/id, ngôn ngữ hiển thị, đoán ngôn ngữ và yêu cầu đổi ngôn ngữ | lavian-bot | M | TASK-001-01, TASK-001-20 | `done` |
| [TASK-001-22](tasks/TASK-001-22.md) | Lệnh /lang chọn ngôn ngữ hiển thị (inline keyboard, lưu bền) | lavian-bot | S | TASK-001-10, TASK-001-21 | `done` |
| [TASK-001-23](tasks/TASK-001-23.md) | Bộ LLM eval đa ngôn ngữ: viết tắt/khẩu ngữ (≥30) và prompt injection (≥45) | lavian-bot | M | TASK-001-08, TASK-001-09, TASK-001-11, TASK-001-17, TASK-001-20, TASK-001-21, TASK-001-25 | `reviewed` |
| [TASK-001-24](tasks/TASK-001-24.md) | PreviousTurnForgetter: xử lý 'đừng nhớ' cho lượt trước, độc lập Telegram | lavian-bot | S | TASK-001-04, TASK-001-08 | `done` |
| [TASK-001-25](tasks/TASK-001-25.md) | Agent LangGraph: tool registry, graph, AgentRunner | lavian-bot | S | TASK-001-03, TASK-001-04, TASK-001-06, TASK-001-07, TASK-001-09 | `done` |
| [TASK-001-26](tasks/TASK-001-26.md) | Xoá bộ nhớ chặn cả lượt đang xử lý (AC-13) | lavian-bot | S | TASK-001-08, TASK-001-11, TASK-001-12 | `done` |
| [TASK-001-27](tasks/TASK-001-27.md) | Quên lượt trước cả khi hết lượt ngày và sát /new (AC-14) | lavian-bot | M | TASK-001-11, TASK-001-16, TASK-001-24 | `done` |
| [TASK-001-28](tasks/TASK-001-28.md) | Worker thử lại khi mất kết nối PostgreSQL hoặc Redis (AC-10) | lavian-bot | S | TASK-001-08, TASK-001-19 | `done` |
| [TASK-001-29](tasks/TASK-001-29.md) | Model tự nhận ra yêu cầu đổi ngôn ngữ, thay mẫu cứng (AC-19) | lavian-bot | M | TASK-001-09, TASK-001-11, TASK-001-21, TASK-001-25 | `done` |
| [TASK-001-30](tasks/TASK-001-30.md) | Rà soát cuối REQ-001: sửa các góp ý còn mở không cần Docker | lavian-bot | M | TASK-001-29 | `done` |
| [TASK-001-31](tasks/TASK-001-31.md) | Model nhận ra yêu cầu đừng nhớ, cùng với mẫu hiện có (AC-14, AC-22) | lavian-bot | M | TASK-001-24, TASK-001-27, TASK-001-29, TASK-001-30 | `done` |
| [TASK-002-01](tasks/TASK-002-01.md) | Thư viện đọc file và cập nhật uv.lock | lavian-bot | S | — | `pending` |
| [TASK-002-02](tasks/TASK-002-02.md) | Schema tài liệu, điều kiện quyền xem và tên hiển thị | lavian-bot | M | — | `implemented` |
| [TASK-002-03](tasks/TASK-002-03.md) | Embedding qua LiteLLM và DocumentSearch lọc quyền trong SQL | lavian-bot | M | TASK-002-02 | `pending` |
| [TASK-002-04](tasks/TASK-002-04.md) | Đọc file trong tiến trình con bị giới hạn: khung, nhận dạng, TXT và MD | lavian-bot | M | — | `pending` |
| [TASK-002-05](tasks/TASK-002-05.md) | DocumentIngestor: chia đoạn, embedding, hoàn tất và thay bản cũ | lavian-bot | M | TASK-002-03, TASK-002-15, TASK-002-16 | `pending` |
| [TASK-002-06](tasks/TASK-002-06.md) | Worker tài liệu: hàng đợi riêng, tải từ Telegram, báo kết quả, quét định kỳ | lavian-bot | M | TASK-002-05 | `pending` |
| [TASK-002-07](tasks/TASK-002-07.md) | Hội thoại nạp tài liệu: trạng thái, nút, văn bản | lavian-bot | M | TASK-002-06, TASK-002-15 | `pending` |
| [TASK-002-08](tasks/TASK-002-08.md) | Lệnh /docs: danh sách, đổi phạm vi, xoá, thử lại | lavian-bot | M | TASK-002-14 | `pending` |
| [TASK-002-09](tasks/TASK-002-09.md) | Agent: công cụ tìm tài liệu, hai bản prompt và kiểm nguồn bằng mã | lavian-bot | M | TASK-002-03, TASK-002-17 | `pending` |
| [TASK-002-10](tasks/TASK-002-10.md) | Nối hỏi đáp tài liệu vào chat: ghi nguồn, bộ nhớ dài hạn, nhật ký | lavian-bot | M | TASK-002-09 | `pending` |
| [TASK-002-11](tasks/TASK-002-11.md) | Nghiệm thu end-to-end REQ-002 với model và Telegram giả (CI) | lavian-bot | M | TASK-002-08, TASK-002-10 | `pending` |
| [TASK-002-12](tasks/TASK-002-12.md) | Bộ eval tài liệu: câu có đáp án, không có đáp án, ngoài quyền | lavian-bot | M | TASK-002-05, TASK-002-10 | `pending` |
| [TASK-002-13](tasks/TASK-002-13.md) | Chạy thật: Docker, bot dev, model và embedding thật | lavian-bot | S | TASK-002-11, TASK-002-12 | `pending` |
| [TASK-002-14](tasks/TASK-002-14.md) | Nhận file trong Telegram: gate, hạn mức riêng, các bước nạp | lavian-bot | M | TASK-002-07 | `pending` |
| [TASK-002-15](tasks/TASK-002-15.md) | DocumentService: tạo, thay, đổi phạm vi, xoá, thử lại, nhật ký | lavian-bot | M | TASK-002-02 | `pending` |
| [TASK-002-16](tasks/TASK-002-16.md) | Bộ đọc PDF, DOCX, XLSX | lavian-bot | M | TASK-002-01, TASK-002-04 | `pending` |
| [TASK-002-17](tasks/TASK-002-17.md) | Dấu nguồn: đọc dấu, đánh số, dòng nguồn, khối đoạn văn | lavian-bot | S | TASK-002-02 | `implemented` |

### Test plans
| ID | Task | Status |
|---|---|---|
| [TEST-001-01](test-plans/TEST-001-01.md) | TASK-001-01 | `ready` |
| [TEST-001-06](test-plans/TEST-001-06.md) | TASK-001-06 | `ready` |
| [TEST-001-07](test-plans/TEST-001-07.md) | TASK-001-07 | `ready` |
| [TEST-001-08](test-plans/TEST-001-08.md) | TASK-001-08 | `ready` |
| [TEST-001-09](test-plans/TEST-001-09.md) | TASK-001-09 | `ready` |
| [TEST-001-10](test-plans/TEST-001-10.md) | TASK-001-10 | `ready` |
| [TEST-001-11](test-plans/TEST-001-11.md) | TASK-001-11 | `ready` |
| [TEST-001-17](test-plans/TEST-001-17.md) | TASK-001-17 | `ready` |
| [TEST-001-19](test-plans/TEST-001-19.md) | TASK-001-19 | `ready` |
| [TEST-001-20](test-plans/TEST-001-20.md) | TASK-001-20 | `ready` |
| [TEST-001-21](test-plans/TEST-001-21.md) | TASK-001-21 | `ready` |
| [TEST-001-23](test-plans/TEST-001-23.md) | TASK-001-23 | `ready` |
| [TEST-001-31](test-plans/TEST-001-31.md) | TASK-001-31 | `ready` |

### ADRs
| ID | Title | Status | Date |
|---|---|---|---|
| [ADR-001](adr/ADR-001.md) | Kiến trúc modular monolith: một tier Python cho bot + API + worker | `proposed` | 2026-12-18 |
| [ADR-002](adr/ADR-002.md) | Nhận update Telegram: webhook qua FastAPI (prod) và long polling (dev), python-telegram-bot dùng như thư viện | `proposed` | 2026-12-18 |
| [ADR-003](adr/ADR-003.md) | Kiến trúc bộ nhớ: phiên ngắn hạn trong Redis, bộ nhớ dài hạn trong Postgres, trích xuất bất đồng bộ qua Celery | `proposed` | 2026-12-18 |
| [ADR-004](adr/ADR-004.md) | Cổng gọi LLM: LiteLLM SDK trong tiến trình sau giao diện LLMGateway | `proposed` | 2026-12-18 |
| [ADR-005](adr/ADR-005.md) | Điều phối agent: LangGraph StateGraph không dùng checkpointer, tool registry lọc theo quyền | `proposed` | 2026-12-18 |
| [ADR-006](adr/ADR-006.md) | Danh tính và phân quyền: Telegram user ID, admin duyệt tay, vai trò cố định, cache Principal 60 giây | `proposed` | 2026-12-18 |
| [ADR-007](adr/ADR-007.md) | Văn bản cố định đa ngôn ngữ: catalog dict Python trong code, không dùng gettext/Fluent | `proposed` | 2026-12-18 |
| [ADR-008](adr/ADR-008.md) | Chọn ngôn ngữ trả lời: model tự theo ngôn ngữ tin nhắn theo quy tắc prompt, tự nhận ra yêu cầu đổi ngôn ngữ và lưu theo phiên qua công cụ, không thêm thư viện nhận diện ngôn ngữ | `proposed` | 2026-12-18 |
| [ADR-009](adr/ADR-009.md) | Mục nhớ đa ngôn ngữ: extractor sinh sẵn bản vi/en/id lúc trích xuất, lưu jsonb, không dịch lúc hiển thị | `proposed` | 2026-12-18 |
| [ADR-010](adr/ADR-010.md) | Chống prompt injection đa ngôn ngữ: chuẩn hoá văn bản + bộ phát hiện tất định làm tín hiệu phụ, không chặn tin; quyền vẫn chỉ từ DB | `proposed` | 2026-12-18 |
| [ADR-011](adr/ADR-011.md) | Tìm đoạn tài liệu: embedding đa ngôn ngữ qua LiteLLM, pgvector quét chính xác, lọc quyền trong SQL | `proposed` | 2026-12-23 |
| [ADR-012](adr/ADR-012.md) | Hỏi đáp tài liệu: model gọi công cụ tìm, mã kiểm nguồn và viết câu không tìm thấy | `proposed` | 2026-12-23 |
| [ADR-013](adr/ADR-013.md) | Tệp gốc: không lưu bản sao, worker tải lại từ Telegram bằng file_id | `proposed` | 2026-12-23 |
| [ADR-014](adr/ADR-014.md) | Đọc file trong tiến trình con bị giới hạn, dùng pypdf, python-docx, openpyxl | `proposed` | 2026-12-23 |
<!-- AUTO-INDEX:END -->

## Notes
<!-- Ghi chú tự do (không bị ghi đè). -->
