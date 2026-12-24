# 2026-12-24 · 06 · Kiểm tra REQ-001 trên Windows

Codex theo yêu cầu người dùng · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

## Phạm vi

Người dùng cho phép polling thật, đánh giá Beeknoee sau hai lượt thử thành công và dùng Redis Cloud Free qua kết nối không mã hóa cho bot thử nghiệm. Chỉ thử với dữ liệu giả. Không dùng cấu hình này cho nhân viên thật. Đã có thay đổi chưa commit của TASK-001-31 và tài liệu trước phiên. Không gán các thay đổi đó cho phiên này.

## File sửa trong phiên

Đường dẫn trong bảng tính từ gốc. Các nhóm trong ngoặc nhọn là các file riêng.

| Đường dẫn | Thay đổi |
|---|---|
| lavian-bot/.env (Git bỏ qua), lavian-bot/.env.example, lavian-bot/README.md | Cấu hình cục bộ và hướng dẫn dùng chung một Redis cho bot và Celery |
| lavian-bot/src/lavian/worker/{celery_app,publisher}.py, lavian-bot/tests/worker/test_publisher.py | Khi URL giống hệt nhau, dùng chung tiền tố cho bên gửi và nhận. Giữ mặc định cũ khi tách database |
| lavian-bot/src/lavian/identity/service.py, lavian-bot/tests/identity/test_service.py | Phân bổ lại thời gian xóa cache, vẫn dưới một giây. Đã kiểm tra trên khóa giả với kết nối Cloud đã mở. Kết nối nguội có thể chậm hơn giới hạn |
| lavian-bot/src/lavian/memory/long_term/repository.py, lavian-bot/tests/memory/test_long_term.py | Không cần đếm riêng khi trang đầu chưa đầy |
| lavian-bot/src/lavian/llm/litellm_gateway.py, lavian-bot/tests/llm/test_litellm_gateway.py | Tôn trọng Retry-After dạng số giây cho HTTP 429, bỏ lần thử lại nếu vượt hạn lượt. Kiểm tra qua HTTP giả sau khi gặp giới hạn thật |
| lavian-bot/tests/llm/test_fake.py, lavian-bot/tests/acceptance/test_identity_conversation_flows.py | Kiểm tra lệnh chờ thay vì phụ thuộc độ phân giải đồng hồ Windows. AC-17 mở giao dịch và chuẩn bị truy vấn PostgreSQL trước khi đo, buộc xác nhận đã gọi AI giả đúng một lần, khôi phục 30 giây cho tin sau |
| spec/tasks/TASK-001-{11,16,17,23,31}.md, spec/SPEC.md | Bằng chứng, phạm vi kiểm chứng, tiến độ |
| memory-bank/current.md, memory-bank/requirements/REQ-001.md, memory-bank/journal/2026/12/24/README.md, memory-bank/journal/2026/12/24/06-req001-validation.md | Bàn giao, chỉ mục và bản ghi mới |

## Xác minh

- Python 3.12, pytest -q -m "not db and not llm_eval" đạt 5504, 40 xfailed, 409 bỏ chọn, 5 cảnh báo. Ruff check và format đạt, mypy src đạt 77 file. Ca đo sleep trượt một lần trước khi chuyển sang kiểm tra trực tiếp lời gọi. AC-17 ban đầu trượt ba ca do độ trễ truy vấn. Sau khi chuẩn bị giao dịch, cả ba đạt trên Supabase. Không sửa giới hạn một giây của bài thử hay giới hạn mặc định của bot.
- Chạy migration trong database tạm trên Supabase bằng fixture, không áp dụng migration vào database chính. Redis cho eval tách khỏi bot. Lệnh dùng bản Redis Windows từ GitHub bị chặn, thay bằng Memurai Developer 4.1.2 do winget xác minh, kiểm tra chữ ký, giải nén tạm và chạy trên loopback, tắt lưu xuống đĩa. Không cài dịch vụ. Bộ nghiệm thu thông thường dùng fakeredis.
- Polling đầu tiên có một lần quá hạn. Phiên Redis Cloud thử với thời hạn AI 40 giây riêng cho tiến trình, nhận phản hồi Telegram, worker nhận tác vụ và có sự kiện trích xuất. Người dùng xác nhận hỏi cơ bản. Đã dừng bot và worker thử nghiệm. Chưa có xác nhận đủ ba ngôn ngữ, câu nối tiếp và /start của người chưa duyệt. Chưa kiểm lại thay đổi thời gian chờ cache khi khởi động nguội qua polling.
- Beeknoee trả đúng công cụ và JSON trong hai lượt thử. Chạy ba nhóm hành vi song song với bộ viết tắt và injection. TASK-001-17 đạt 60/100, trong 40 ca trượt có 36 ca bị giới hạn. HTTP 429 xác nhận hết hạn mức ngày, không kết luận đó là lỗi ngôn ngữ. Không tự chạy lại khi chưa đủ hạn mức. Không ghi nội dung phản hồi vào Git.
- TASK-001-23 đạt 28/36 viết tắt và 6/48 injection. Thiếu phản hồi ở 41 ca injection, lỗi trích xuất ở một ca. File xem lại ngoài Git trong thư mục tạm của người dùng, chưa có người đọc. Đã tắt Memurai. Các lần chạy đang diễn ra dùng mã lúc khởi động, chưa đánh giá lại với model thật sau khi sửa xử lý Retry-After.
- Kết quả PostgreSQL thu khi tiếp tục phiên: 24 ca đạt trước khi dừng ở AC-17, nhóm danh tính chạy lại 12 đạt và 3 AC-17 sau sửa đều đạt, 11 ca database đạt, 27 ca AC-14/22 đạt, 64/65 ca còn lại đạt. Ca AC-13 ở giây 119 được xử lý trong [phiên 07](07-req001-followup.md).
