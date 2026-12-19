# Quản trị nhân viên trong chat riêng

[TASK-001-06](../../../spec/tasks/TASK-001-06.md) · [TASK-001-13](../../../spec/tasks/TASK-001-13.md) · [Cú pháp](../../../lavian-bot/README.md)

## Hành vi

- Lần đầu nhân viên gửi `/start`, bot ghi nhận yêu cầu và báo cho các admin hoạt động. Gửi lại không tạo thông báo trùng.
- `/pending` hiển thị tối đa 50 yêu cầu cũ nhất theo múi giờ cấu hình. `/approve` nhận tài khoản chờ duyệt hoặc ID mới. Nhân viên nhận thông báo theo ngôn ngữ của mình. Nếu gửi thất bại, kết quả duyệt vẫn được giữ.
- `/whois`, [`/setname`](setname.md), `/setdept`, `/setrole` phục vụ tra cứu và quản lý hồ sơ. Chỉ hồ sơ đã duyệt mới được sửa.
- `/block` và `/unblock` đổi trạng thái rồi xóa phiên chat ngắn hạn. Không thể khóa hoặc hạ quyền admin hoạt động cuối cùng. Tài khoản thường nhận phản hồi giống lệnh lạ khi gõ lệnh admin.

## Bằng chứng

[Service và kiểm thử đồng thời](../../journal/2026/12/18/07-identity.md) · [Handler và thông báo](../../journal/2026/12/18/08-admin.md)

Đã kiểm tra với PostgreSQL tạm, fakeredis và Telegram giả lập. Còn kiểm tra trên bot dev, Redis thật và tích hợp đầy đủ các bước kiểm soát đầu vào của TASK-001-10.
