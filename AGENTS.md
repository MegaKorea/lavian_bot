# LAVIAN-BOT

Trao đổi bằng tiếng Việt. Khi bắt đầu công việc trong repo, đọc [bàn giao hiện tại](memory-bank/current.md) và chỉ mở hồ sơ liên quan. Kiểm tra lại mã và spec trước khi dựa vào ghi chú.

Trước khi kết thúc phiên có thay đổi hoặc phát hiện đáng lưu, cập nhật [Memory Bank](memory-bank/README.md) theo quy trình trong đó. Ghi file thực sự sửa, lý do, kiểm thử, việc còn lại và nguồn đóng góp. Kiểm tra Git từ thư mục gốc, bao gồm mã Python trong `lavian-bot/`. Giữ nguyên thay đổi có sẵn của người khác. Không ghi bí mật hoặc dữ liệu nhân viên vào nhật ký.

## Coding standards

- Viết **tất cả comment và docstring bằng tiếng Anh**, kể cả trong test và script. Dùng tiếng Anh cho tên biến, hàm, lớp, module và commit message. Chỉ thêm comment khi cần giải thích lý do, ràng buộc hoặc trường hợp đặc biệt.
- Đặt tên rõ nghĩa, giữ mỗi hàm tập trung vào một nhiệm vụ. Ưu tiên luồng xử lý dễ đọc, giảm lồng điều kiện, loại bỏ mã chết và tránh lặp logic. Chỉ tạo lớp trừu tượng khi có nhu cầu cụ thể.
- Chia thư mục theo chức năng và giữ ranh giới trách nhiệm rõ ràng. Trong `lavian-bot/src/lavian/`, đặt xử lý Telegram ở `bot/`, quy tắc nghiệp vụ trong service của từng module, truy vấn dữ liệu trong repository. Đặt test tương ứng trong `lavian-bot/tests/`. Tránh gom chức năng không liên quan vào một file tiện ích chung.
- Không hard-code token, mật khẩu, ID tài khoản, URL dịch vụ, đường dẫn máy cá nhân hay tham số thay đổi theo môi trường. Đọc qua `Settings` và biến môi trường. Khi thêm cấu hình, cập nhật `.env.example` bằng giá trị mẫu an toàn.
- Dùng hằng có tên hoặc enum cho quy tắc cố định và giá trị dùng chung. Đặt thông báo cho người dùng trong catalog `i18n/` và gọi qua `t()`. Tránh rải số và chuỗi khó hiểu trong logic.
- Kiểm tra đầu vào và quyền tại nơi thực thi nghiệp vụ. Xử lý lỗi cụ thể, không nuốt lỗi âm thầm, không ghi bí mật hay dữ liệu cá nhân vào log.
- Khi đổi hành vi, thêm hoặc cập nhật test cho luồng chính, trường hợp biên và lỗi. Chạy pytest, Ruff và mypy cho phần Python liên quan. Ghi rõ kết quả và phần chưa kiểm tra khi bàn giao.
