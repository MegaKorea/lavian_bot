# 10 · Đặc tả REQ-002: hỏi đáp tài liệu công ty

[Mục lục ngày](README.md) · [Bàn giao](../../../../current.md) · [REQ-002](../../../../requirements/REQ-002.md)

## Quyết định của người dùng

- 23/12/2026: đồng ý mọi đề xuất mặc định của REQ-002, sau đó duyệt DESIGN-002 theo mặc định.
- 24/12/2026: TASK-001-31 và 17 task của REQ-002 được tự commit, mở PR và merge khi review và CI đạt. Vẫn phải hỏi khi cách sửa làm đổi hành vi của bot, khi cần cài phần mềm, hoặc khi tốn phí.
- 24/12/2026: cho cài `uv`. Chọn "vẫn quên" cho yêu cầu "đừng nhớ" được nhận ra sau khi bot đã đọc tài liệu (B14).

## Kết quả

- REQ-002 có 24 tiêu chí: nạp tài liệu, hỏi đáp có nguồn, phân quyền, an toàn, chất lượng đo được.
- DESIGN-002 qua ba vòng review độc lập: vòng 1 CHANGES NEEDED (7 major), vòng 2 CHANGES NEEDED (1 major), vòng 3 APPROVED.
- `uv` chỉ cần cho TASK-002-01 và 16. Các task nền khác làm được ngay.
- Sau khi duyệt, thiết kế được khớp với TASK-001-31: quy tắc về dấu nguồn đổi số thành `[LV-R11]`. Review vòng 4 cho phần này: 2 major, 5 minor, đã sửa hết. Điểm khác bản đã duyệt (B14) đã được người dùng xác nhận.

| Thao tác | Đường dẫn từ gốc |
|---|---|
| Thêm | `spec/requirements/REQ-002.md`, `spec/design/DESIGN-002.md`, `spec/adr/ADR-011.md` tới `ADR-014.md`, `spec/tasks/TASK-002-01.md` tới `TASK-002-17.md` |
| Sửa | `spec/SPEC.md` (sinh tự động), `memory-bank/` |

## Kiểm tra

- `node scripts/spec.mjs lint`: 0 lỗi, 6 cảnh báo cũ của REQ-001 (task `done` không có kế hoạch test).
- Không đổi mã, nên không chạy pytest tại máy.

## Việc còn lại

- Làm TASK-002-02, 04 trước; 15, 03, 17 theo sau 02.
- ADR-001 tới ADR-014 vẫn `proposed`, chờ người dùng quyết.
