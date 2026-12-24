# 2026-12-24 · 04 · Xác thực Redis

Codex · [Ngày](README.md) · [REQ-001](../../../../requirements/REQ-001.md)

Theo câu hỏi người dùng, kiểm tra lại trên Windows. PING không xác thực trả NOAUTH, bắt tay TLS lỗi WRONG_VERSION_NUMBER. Chưa gửi mật khẩu. [Redis](https://redis.io/docs/latest/operate/rc/security/database-security/tls-ssl/) chỉ hỗ trợ TLS trên Essentials trả phí và Pro. Cần chọn kết nối mã hóa và xử lý cách ly dữ liệu trước khi chạy thật.

Chỉ thêm bản ghi này, sửa memory-bank/current.md và memory-bank/journal/2026/12/24/README.md để lưu kết luận. Không đổi mã hay cấu hình, chưa chạy bot.
