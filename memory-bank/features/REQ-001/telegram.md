# Lõi Telegram · TASK-001-10

[Đặc tả](../../../spec/tasks/TASK-001-10.md) · [Mã kiểm soát đầu vào](../../../lavian-bot/src/lavian/bot/gates.py) · [Lệnh quản trị](admin.md)

## Menu lệnh trong chat riêng

[Ngày 24/12/2026](../../journal/2026/12/24/08-live-eval.md), Codex đã đăng ký menu trên bot thử nghiệm từ danh sách lệnh trong ứng dụng. Gõ `/` để chọn /start, /help, /new, /lang, /memory hoặc /forget. Chat riêng của Admin đã cấu hình có thêm /pending, /approve, /block, /unblock, /setrole, /setdept, /setname và /whois. Telegram chọn mô tả theo ngôn ngữ giao diện, mặc định tiếng Việt.

Menu lưu tại Telegram. Khi đổi bot, tài khoản quản trị hoặc danh sách lệnh cần đồng bộ lại menu. Quyền thực thi vẫn do bot kiểm tra. Tài khoản chưa duyệt chỉ dùng được /start.

## Trình tự xử lý

| Bước | Hành vi |
|---|---|
| G0 | Chỉ nhận tin nhắn hoặc callback trong chat riêng. Bỏ qua nhóm trước khi dùng Redis hay DB. |
| G1 | Dùng ID của update để loại bản trùng trong 24 giờ. |
| G2 | Tra hồ sơ và chọn ngôn ngữ cho từng update. Người lạ hoặc chờ duyệt được dùng `/start` tối đa 5 lần/phút theo mặc định. Phản hồi từ chối khác có giới hạn riêng. Callback không hợp lệ được xác nhận và dừng. |
| G3 | Tính hạn mức theo phút cho tài khoản hoạt động, kể cả callback. Khi vượt, thông báo giờ đặt lại theo cấu hình. Chỉ cập nhật mã ngôn ngữ Telegram sau khi qua hạn mức. |
| G4 | Kiểm tra tin văn bản theo giới hạn mặc định 4.000 ký tự. Tin có chú thích kèm ảnh vẫn là tin đa phương tiện. Callback bỏ qua bước này. |

## Khi có lỗi

Lỗi ngoài dự kiến được log bằng `handler.error` (chỉ kiểu lỗi), trả lời `ai_busy` trong chat riêng và luôn dừng chuỗi handler. Lỗi do Telegram trả về chỉ được log. Khi Redis hoặc PostgreSQL hỏng, câu trả lời này chưa bị giới hạn tần suất, [chờ quyết định](../../journal/2026/12/22/02-telegram-core-10.md).

## Thêm handler

Trong [thư mục handlers](../../../lavian-bot/src/lavian/bot/handlers/), tạo module có `ORDER` và `register(application, container)`. Đăng ký lệnh qua `add_command` và đặt mô tả trong catalog. Handler dùng `context.user_data["principal"]` và `context.user_data["lang"]` riêng cho update đang xử lý. Trạng thái cần giữ qua nhiều lượt phải nằm trong dịch vụ lưu trữ.

## Phạm vi còn lại

Container có dịch vụ đọc và xóa bộ nhớ theo chủ sở hữu, snapshot Redis, khóa ghi và danh sách chờ xóa. Ghi ký ức qua bộ lọc và lõi trích xuất đã có (TASK-001-07, 08, 20) nhưng chưa nối vào hội thoại. Xử lý yêu cầu quên lượt trước thuộc TASK-001-24. Giới hạn theo ngày khi gọi AI thuộc TASK-001-11. Chưa có webhook hoặc hội thoại AI trong task này.

## Bằng chứng

[Kết quả kiểm tra ngày 19/12/2026](../../journal/2026/12/19/02-task-10.md). CI khi đó đạt 430 test với PostgreSQL 16. [Bổ sung và review ngày 22/12/2026](../../journal/2026/12/22/02-telegram-core-10.md) đạt tại máy, chưa chạy CI. Chưa thử bot dev và Redis thật.
