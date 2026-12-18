# Memory Bank · LAVIAN-BOT

[Bắt đầu từ bàn giao hiện tại](current.md) · [Tổng quan REQ-001](requirements/REQ-001.md) · [Quy ước cập nhật](#cap-nhat)

Kho này lưu lịch sử phát triển cho người làm dự án, Codex và Claude Code. Dữ liệu hội thoại nhân viên nằm ngoài phạm vi.

Repo tài liệu công khai. Chỉ dùng liên kết Markdown đến file có trong repo. Các đường dẫn dạng `lavian-bot/…` và tài liệu đang soạn được ghi tương đối từ thư mục gốc để tra trong workspace cục bộ.

| Cần biết | Tra ở đâu | Ví dụ |
|---|---|---|
| Đang dở việc gì | `current.md` | [Bàn giao](current.md) |
| Ngày đó làm gì | `journal/YYYY/MM/DD/README.md` | [18/12/2026](journal/2026/12/18/README.md) |
| Phiên nào sửa file nào, kiểm tra ra sao | `journal/YYYY/MM/DD/NN-ten-viec.md` | [Phiên đổi tên](journal/2026/12/18/01-setname.md) |
| Tính năng hoạt động đến đâu | `features/REQ-NNN/ten-tinh-nang.md` | [Đổi tên](features/REQ-001/setname.md) |
| Lỗi nào còn mở, đã sửa thế nào | `issues/ma-loi.md` | [Timeout LiteLLM](issues/LLM-001.md) |
| Tiến độ theo yêu cầu | `requirements/REQ-NNN.md` | [REQ-001](requirements/REQ-001.md) |

Tìm lịch sử một file từ thư mục gốc bằng `rg -F "identity/service.py" memory-bank/journal`. Tìm theo tiêu chí bằng `rg -F "AC-29" memory-bank`.

<a id="cap-nhat"></a>
## Cập nhật

1. **Đầu phiên** đọc `current.md` và hồ sơ liên quan. Đối chiếu với spec, mã và kết quả chạy thực tế. Xem `git status --short -uall` và `git -C lavian-bot status --short -uall`. Hai repo có lịch sử riêng. Nếu đã có file sửa dở, lưu ý ranh giới công việc ngay từ đầu.
2. **Trong phiên** theo dõi đường dẫn tương đối từ gốc, thao tác thêm/sửa/xóa/đổi tên và lý do. Phân biệt file chỉ đọc với file đã sửa. Git không xác định được tác giả của mọi thay đổi chưa commit.
3. **Cuối phiên** có thay đổi hoặc phát hiện đáng lưu, tạo một [bản ghi phiên](templates/session.md) theo giờ Việt Nam, tăng số thứ tự trong ngày. Thêm một dòng liên kết vào bảng ngày, tạo bảng nếu chưa có. Ghi rõ người hoặc công cụ thực hiện. Nếu chỉ hỏi đáp lặp lại, bỏ qua.
4. Cập nhật [hồ sơ tính năng](templates/feature.md), [hồ sơ lỗi](templates/issue.md) và trang yêu cầu khi có thay đổi tương ứng. Liên kết về phiên chứa bằng chứng. Khi sửa lỗi, giữ lại triệu chứng ban đầu, thêm nguyên nhân đã xác minh, cách sửa và kết quả chạy lại.
5. **Bàn giao** thay nội dung ngắn của `current.md` bằng trạng thái mới nhất, liên kết ngày và phiên, việc tiếp theo và vướng mắc. Giữ lịch sử trong nhật ký. Soát liên kết và đường dẫn trước khi báo cáo.

Không tự đổi trạng thái trong `spec/` dựa trên ghi chú. Quyết định kiến trúc đã chốt dẫn về [ADR](../spec/adr/), tránh chép lại. Không ghi token, nội dung `.env`, URL có mật khẩu, tên hoặc ID nhân viên thật, nội dung chat hay log thô. Ghi “chưa chạy” nếu thiếu bằng chứng.
