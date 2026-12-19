# Lõi Telegram · TASK-001-10

[Đặc tả](../../../spec/tasks/TASK-001-10.md) · [Mã kiểm soát đầu vào](../../../lavian-bot/src/lavian/bot/gates.py) · [Lệnh quản trị](admin.md)

## Trình tự xử lý

| Bước | Hành vi |
|---|---|
| G0 | Chỉ nhận tin nhắn hoặc callback trong chat riêng. Bỏ qua nhóm trước khi dùng Redis hay DB. |
| G1 | Dùng ID của update để loại bản trùng trong 24 giờ. |
| G2 | Tra hồ sơ và chọn ngôn ngữ cho từng update. Người lạ hoặc chờ duyệt được dùng `/start` tối đa 5 lần/phút theo mặc định. Phản hồi từ chối khác có giới hạn riêng. Callback không hợp lệ được xác nhận và dừng. |
| G3 | Tính hạn mức theo phút cho tài khoản hoạt động, kể cả callback. Khi vượt, thông báo giờ đặt lại theo cấu hình. Chỉ cập nhật mã ngôn ngữ Telegram sau khi qua hạn mức. |
| G4 | Kiểm tra tin văn bản theo giới hạn mặc định 4.000 ký tự. Tin có chú thích kèm ảnh vẫn là tin đa phương tiện. Callback bỏ qua bước này. |

## Thêm handler

Trong [thư mục handlers](../../../lavian-bot/src/lavian/bot/handlers/), tạo module có `ORDER` và `register(application, container)`. Đăng ký lệnh qua `add_command` và đặt mô tả trong catalog. Handler dùng `context.user_data["principal"]` và `context.user_data["lang"]` riêng cho update đang xử lý. Trạng thái cần giữ qua nhiều lượt phải nằm trong dịch vụ lưu trữ.

## Phạm vi còn lại

Container có dịch vụ đọc và xóa bộ nhớ theo chủ sở hữu, snapshot Redis, khóa ghi và danh sách chờ xóa. Ghi ký ức qua bộ lọc, trích xuất AI và xử lý yêu cầu quên lượt trước vẫn thuộc TASK-001-07, 08, 20 và 24. Giới hạn theo ngày khi gọi AI thuộc TASK-001-11. Chưa có webhook hoặc hội thoại AI trong task này.

## Bằng chứng

[Kết quả kiểm tra ngày 19/12/2026](../../journal/2026/12/19/02-task-10.md). CI đạt 430 test với PostgreSQL 16. Chưa thử bot dev và Redis thật.
