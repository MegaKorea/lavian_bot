# 2026-12-24 · 07 · Xác nhận xóa và review TASK-001-31

Codex và reviewer độc lập theo yêu cầu người dùng · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md) · [Phiên trước](06-req001-validation.md)

## Điểm xuất phát và kết quả

Giữ thay đổi chưa commit từ trước, gồm phần triển khai ban đầu TASK-001-31. Khi tiếp tục, bộ nghiệm thu PostgreSQL đã chạy xong. AC-13 bấm xác nhận ở giây 119 báo hết hạn. Redis vẫn đếm thời gian thật chờ đọc lại danh tính trên Supabase trong khi test trừ nguyên 119 giây. Làm mới danh tính sau 90 giây giả lập rồi trừ thời gian truy vấn khỏi phần còn lại. Giữ cả hai mốc 119 và 120 giây và không thay đổi hành vi xóa ngoài test. Trên kết nối chậm, yêu cầu đến sát giờ vẫn có thể hết hạn trước khi máy chủ xử lý.

Reviewer chỉ đọc phát hiện hai lỗi ở luồng quên. Codex sửa cách dựng lại lịch sử sau khi quên để loại đối số của mọi công cụ đã gọi, bỏ văn bản cuối nếu model tiếp tục gọi quên khi đã hết vòng. Kiểm tra cả tin gửi cho người dùng lẫn lịch sử. Reviewer phê duyệt vòng hai, chạy 12 test chọn lọc sau sửa. Không gọi thêm model thật.

## File thay đổi

| Đường dẫn từ gốc | Lý do |
|---|---|
| lavian-bot/tests/acceptance/test_memory_flows.py | Bù thời gian thực trong AC-13 |
| lavian-bot/src/lavian/agent/graph.py | Ngăn nội dung vừa quên xuất hiện lại |
| lavian-bot/tests/agent/test_runner.py, lavian-bot/tests/bot/test_chat.py | Hồi quy hai lỗi reviewer phát hiện |
| spec/adr/ADR-005.md, spec/design/DESIGN-001.md, spec/tasks/TASK-001-31.md, spec/SPEC.md | Ghi hành vi, kết quả review và trạng thái |
| spec/test-plans/TEST-001-31.md | Thêm bảng đối chiếu các ca AC-14 và AC-22 với kiểm thử hiện có |
| memory-bank/current.md, memory-bank/requirements/REQ-001.md | Cập nhật tiến độ và việc còn thiếu |
| memory-bank/journal/2026/12/24/README.md, memory-bank/journal/2026/12/24/06-req001-validation.md, memory-bank/journal/2026/12/24/07-req001-followup.md | Mục lục, kết quả còn lại và bản ghi mới |

## Xác minh

Ca AC-13 trên PostgreSQL tạm đạt khi chạy lại. Tổng cộng 142 ca đã có kết quả đạt qua nhiều lần chạy và các bản sửa, không phải một lần chạy liên tục. Bộ mẫu do_not_remember đạt 797 ca. Gate review và validate TASK-001-31 đạt. Chưa commit. Còn kết quả thực tế của task 11, 16, 17, 23 như [phiên 06](06-req001-validation.md).

Sau khi sửa theo review, bốn ca AC-14 chạy lại trên PostgreSQL tạm đều đạt. Pytest không chọn db và llm_eval đạt 5507, 409 bỏ chọn, 40 xfailed, 5 cảnh báo. Ruff check và format đạt, mypy src đạt 77 file. TASK-001-31 chuyển sang done. Spec lint không có lỗi, còn sáu cảnh báo cũ về thiếu kế hoạch test.

Người dùng xác nhận mới thử hội thoại một phần. Đã mở lại polling Telegram thật trong bảy phút với PostgreSQL tạm và Redis Cloud, tắt kết nối model cho tiến trình thử. Chưa ghi nhận Telegram trả về đúng thông báo chờ duyệt kèm ID từ /start. Bot thoát bình thường. Gate validate REQ-001 chưa đạt vì 11, 16, 17 và 23 còn reviewed.
