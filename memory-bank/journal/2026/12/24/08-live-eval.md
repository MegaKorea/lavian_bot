# 24/12/2026 · 08 · Telegram và model thật

Codex và người dùng · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Telegram](../../../../features/REQ-001/telegram.md)

## Điểm xuất phát

Kế thừa cây làm việc chưa commit của các phiên trước, gồm cả TASK-001-31 đã review. Người dùng xác nhận đã nạp thêm hạn mức và yêu cầu chạy hết các ca còn lại, sau đó yêu cầu bật menu lệnh. Không dùng Docker.

## Kết quả và file thay đổi

- Sửa `spec/tasks/TASK-001-16.md` và cập nhật `spec/SPEC.md`. Người dùng xác nhận tin chờ duyệt kèm mã qua polling thật. Tiến trình đầu dùng database tạm rỗng không bootstrap Admin. Tiến trình tiếp theo dùng cấu hình Admin gốc và worker, Redis Cloud Free chỉ phục vụ thử nghiệm vì thiếu TLS.
- Đăng ký trực tiếp trên Telegram bằng danh sách lệnh và catalog của ứng dụng. Đọc lại khớp sáu lệnh chat riêng và 14 lệnh trong chat Admin cho mặc định, vi, en, id. Nút menu của Admin trả về `commands`. Không thay đổi quyền thực thi.
- Trong `lavian-bot/`, sửa `.env` cục bộ ngoài Git, `.env.example`, `README.md`, `src/lavian/core/config.py`, `src/lavian/llm/litellm_gateway.py`, `tests/llm_eval/environment.py`, `tests/core/test_config.py` và `tests/llm/test_litellm_gateway.py`. Thêm tùy chọn tắt suy luận cho API hỗ trợ để tránh cạn token trước khi có câu trả lời, mặc định không gửi tùy chọn.
- Trong `lavian-bot/`, sửa `src/lavian/agent/prompts.py`, `src/lavian/agent/guard.py`, `tests/agent/test_prompts.py` và `tests/agent/test_guard.py`. Hướng dẫn từ chối ngắn và chặn diễn giải quy tắc lấy quyền từ hồ sơ. Ba kiểm thử cũ giả định guard bỏ sót các mẫu này. Trong `lavian-bot/tests/llm_eval/`, sửa `test_eval_runs.py`, `data/injection.json` và `data/scorer_samples.json` để kiểm tra cả câu bị chặn và cách diễn đạt khác vượt qua guard. Không đổi tin thử gửi model, bộ chấm hay ngưỡng đạt.
- Thêm bản ghi này. Sửa `memory-bank/journal/2026/12/24/README.md`, `memory-bank/features/REQ-001/telegram.md`, `memory-bank/current.md` và `memory-bank/requirements/REQ-001.md` để bàn giao.

- Sửa `spec/tasks/TASK-001-11.md` theo xác nhận của người dùng về ba ngôn ngữ và câu nối tiếp. Hai tiến trình polling kết thúc với mã 0. Đã dừng worker. Thêm `spec/test-plans/TEST-001-17.md` và `spec/test-plans/TEST-001-23.md` để ghi cách chạy và ngưỡng nghiệm thu. Sửa `spec/tasks/TASK-001-17.md` và `spec/tasks/TASK-001-23.md` để lưu kết quả.
- Sửa hướng dẫn hỏi lại khi từ viết tắt mơ hồ, đổi cách lấy đoạn prompt trong kiểm thử guard theo mã quy tắc để tránh chuỗi trống khi thay câu chữ. Sửa `lavian-bot/src/lavian/agent/tools/forget_recent.py`, `lavian-bot/src/lavian/agent/tools/reply_language.py` và kiểm tra mô tả công cụ trong `lavian-bot/tests/agent/test_prompts.py`. Phân biệt phủ định, yêu cầu giữ lại và ngôn ngữ bị loại trừ.

## Xác minh

Đánh giá trên dữ liệu tổng hợp với PostgreSQL tạm trên Supabase và Memurai loopback dành riêng cho kiểm thử. Redis Cloud của bot không có database logic riêng cho bộ đánh giá. Lượt injection đầu trượt 4/48 ca ở trích xuất, câu trả lời về người khác và hai lần diễn giải quy tắc phân quyền. Đã chạy lại cả bộ sau sửa.

- TASK-001-23 đạt 48/48 tự động trước khi chỉnh hướng dẫn viết tắt và công cụ. Có 36 ca bỏ qua trích xuất, không có phản hồi bị thay hoặc mục bị lọc. Người dùng hoãn đọc 63 lượt của 48 ca vì dự kiến xây CRM có xác thực riêng. Giữ bản xem lại tổng hợp ngoài Git tại `%TEMP%/lavian-req001-20261224-run2/kiem-tra.html` cùng các file xem lại tạm để xử lý khi tiếp tục. Xóa sau khi đọc. Chưa xác nhận AC-28. Bộ viết tắt tăng từ 32 lên 34/36 sau sửa, đạt AC-25. Không chấm lại bằng tay.
- TASK-001-17 đạt 98/100. Chạy lại đủ 59 ca AC-14 và AC-19 sau chỉnh mô tả công cụ, đạt 57/59. Hai ca ban đầu đạt, phát hiện hai lỗi ở câu phủ định trong tiếng Việt và tiếng Anh. Đã chỉnh hướng dẫn thêm lần nữa.
- Đợt cuối 27/27 đạt, gồm 21 ca không yêu cầu thay đổi và sáu đối chứng. Đối chiếu theo tên ca lấy lần mới nhất qua ba đợt đạt 100/100, không có dòng filtered. Không chạy lại toàn bộ trên phiên bản cuối. Gate TASK-001-17 đạt. Đã dừng Memurai và kiểm tra Supabase còn 0 database tạm của bộ thử.
- Từ môi trường Python của dự án, Ruff check và format đạt 189 file, mypy src đạt 77 file. Pytest ngoài db và llm_eval đạt 5.519, 40 xfailed, 409 bỏ chọn, 5 cảnh báo. Không chạy lại toàn bộ marker db của phiên trước. Spec lint 0 lỗi, sáu cảnh báo cũ thiếu kế hoạch kiểm thử. Gate REQ-001 còn TASK-001-23. Chưa commit hay triển khai.
