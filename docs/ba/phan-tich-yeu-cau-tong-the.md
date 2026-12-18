# Phân tích yêu cầu tổng thể — LAVIAN-BOT

> Trạng thái: bản phân tích BA, **chưa xác nhận**. Mỗi epic dưới đây sẽ thành một REQ riêng và đi qua đủ các gate.
> Ngày: 2026-12-18

## 1. Bối cảnh & mục tiêu

Doanh nghiệp muốn một trợ lý AI trên Telegram mà nhân viên dùng hằng ngày để: hỏi đáp, tra cứu dữ liệu,
nhận/giao việc, nhận báo cáo và phối hợp trong nhóm — thay cho việc lục tài liệu, hỏi người khác, hoặc mở nhiều
hệ thống riêng lẻ. Bot phải **nhớ từng nhân viên** để không phải giải thích lại ngữ cảnh mỗi lần.

## 2. Đối tượng sử dụng (personas)

| Persona | Nhu cầu chính |
|---|---|
| Nhân viên | Hỏi đáp quy trình/chính sách, tra số liệu được phép xem, nhận việc, báo tiến độ |
| Quản lý / trưởng nhóm | Giao việc, theo dõi tiến độ, nhận báo cáo định kỳ, hỏi số liệu của bộ phận |
| Ban giám đốc | Báo cáo tổng hợp, hỏi số liệu toàn công ty |
| Quản trị viên bot (admin) | Thêm/khoá nhân viên, phân quyền, nạp tài liệu tri thức, cấu hình nhóm |

## 3. Phân rã thành epic (đề xuất thứ tự)

| # | Epic | Giá trị | Size | Phụ thuộc |
|---|---|---|---|---|
| **REQ-001** | Nền tảng trợ lý hội thoại: nhận diện nhân viên + bộ nhớ | Nền móng: biết "ai đang nói", nhớ ngữ cảnh, trả lời tự nhiên | L | — |
| REQ-002 | Hỏi đáp tri thức doanh nghiệp (tài liệu nội bộ) | Trả lời dựa trên tài liệu công ty, có trích nguồn | L | 001 |
| REQ-003 | Truy vấn dữ liệu nghiệp vụ bằng ngôn ngữ tự nhiên | Hỏi số liệu (doanh thu, tồn kho, KPI…) theo quyền | L | 001 |
| REQ-004 | Giao việc & theo dõi công việc | Giao, nhận, cập nhật, nhắc hạn công việc qua chat | L | 001 |
| REQ-005 | Báo cáo theo yêu cầu & định kỳ | Tự gửi báo cáo cho đúng người, đúng lịch | M–L | 003, 004 |
| REQ-006 | Tương tác trong nhóm Telegram | Bot hoạt động trong group: trả lời khi được gọi, tóm tắt, nhắc việc | M–L | 001, 004 |
| REQ-007 | Quản trị & phân quyền (admin) | Quản lý nhân viên, vai trò, phạm vi dữ liệu | M | 001 (có thể gộp một phần vào 001) |

**MVP đề xuất:** REQ-001 + REQ-002 — đủ để nhân viên dùng thật và đo được giá trị.

> Chi tiết từng module, mức ưu tiên và lộ trình theo giai đoạn: `docs/ba/scope-chi-tiet.md`.

## 4. Yêu cầu phi chức năng (áp dụng cho mọi epic)

- **Bảo mật & phân quyền:** chỉ nhân viên đã được duyệt mới dùng được; mỗi câu trả lời chỉ dùng dữ liệu người hỏi được phép xem.
- **Riêng tư:** nhân viên xem được và yêu cầu xoá bộ nhớ của chính mình; không lộ bộ nhớ của người này cho người khác.
- **Chống prompt injection:** nội dung chat/tài liệu là dữ liệu, không phải lệnh cho bot.
- **Hiệu năng:** phản hồi đầu tiên (hoặc chỉ báo "đang xử lý") ≤ 3 giây; câu trả lời hoàn chỉnh thường ≤ 15 giây.
- **Chi phí AI:** giới hạn lượt dùng theo người/ngày; có thể đổi model mà không đổi trải nghiệm.
- **Kiểm toán:** ghi lại ai đã hỏi/được trả loại dữ liệu nghiệp vụ nào (không ghi nội dung nếu không bắt buộc).
- **Ngôn ngữ:** tiếng Việt, tiếng Anh, tiếng Indonesia (kể cả viết tắt/khẩu ngữ chat phổ biến) — xem REQ-001 AC-19..AC-28.

## 5. Ràng buộc của nền tảng Telegram cần lưu ý (ảnh hưởng đến yêu cầu)

1. **Bot không thể tự nhắn riêng cho người chưa từng bấm /start với bot.** → Muốn gửi báo cáo/giao việc qua tin nhắn riêng,
   mỗi nhân viên phải kích hoạt bot một lần (quy trình onboarding).
2. **Privacy mode trong nhóm:** mặc định bot chỉ thấy lệnh `/…`, tin nhắc @bot và tin trả lời bot. Muốn tóm tắt hội thoại nhóm
   thì phải tắt privacy mode (bot đọc mọi tin) — đây là quyết định về quyền riêng tư.
3. Bot không đọc được tin nhắn của bot khác; không xem được lịch sử nhóm trước khi được thêm vào.
4. Giới hạn tốc độ gửi tin (khoảng 30 tin/giây toàn bot, ~20 tin/phút mỗi nhóm) → gửi báo cáo hàng loạt cần xếp hàng.
5. Tin nhắn tối đa 4096 ký tự → báo cáo dài phải chia nhỏ hoặc gửi file.

## 6. Ràng buộc kỹ thuật người dùng đã chọn (để architect dùng, không thuộc REQ)

python-telegram-bot · LangGraph (điều phối agent & memory) · FastAPI · PostgreSQL + SQLAlchemy · pgvector · Redis · Celery · LiteLLM.

## 7. Câu hỏi mở cấp dự án

Xem danh sách câu hỏi kèm mặc định trong REQ-001 và tin nhắn phân tích gửi người dùng.
