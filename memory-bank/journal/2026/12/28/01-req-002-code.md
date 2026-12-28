# 2026-12-28 · 01 · Mã của REQ-002: đọc, nạp, tìm, trả lời, worker

Claude Code · TASK-002-01 tới 06, 09, 10, 15, 16, 17 · [Mục lục ngày](README.md) · [Bàn giao](../../../../current.md) · [REQ-002](../../../../requirements/REQ-002.md)

## Mục tiêu và điểm xuất phát

Làm 17 task của REQ-002 theo thứ tự phụ thuộc, từ ngày 24/12. Các ngày 25 và 26 bị ngắt giữa chừng, không có bản ghi riêng; phiên này gộp cả đợt. Ngày 28/12 người dùng yêu cầu làm nốt task 05 và 06, commit rồi dừng.

## Kết quả

Mỗi task qua review độc lập, validate và CI. Chi tiết, số đo và giới hạn nằm trong từng file `spec/tasks/TASK-002-NN.md`.

| Task | PR | Có thêm gì |
|---|---|---|
| 01 | [#23](https://github.com/MegaKorea/lavian_bot/pull/23) | Thư viện đọc file, cổng embedding |
| 02 | [#24](https://github.com/MegaKorea/lavian_bot/pull/24) | Bảng tài liệu và đoạn, cấu hình |
| 15 | [#25](https://github.com/MegaKorea/lavian_bot/pull/25) | `DocumentService`: thêm, xem, đổi phạm vi, thử lại, xoá |
| 17 | [#26](https://github.com/MegaKorea/lavian_bot/pull/26) | Đọc dấu nguồn trong câu trả lời |
| 04 | [#27](https://github.com/MegaKorea/lavian_bot/pull/27) | Đọc TXT, MD trong tiến trình con có giới hạn |
| 03 | [#28](https://github.com/MegaKorea/lavian_bot/pull/28) | Tìm theo quyền; 30.000 đoạn, chậm nhất 306 ms |
| 09 | [#29](https://github.com/MegaKorea/lavian_bot/pull/29) | Agent tìm tài liệu, mã kiểm nguồn |
| 16 | [#30](https://github.com/MegaKorea/lavian_bot/pull/30) | Đọc PDF, DOCX, XLSX |
| 10 | [#31](https://github.com/MegaKorea/lavian_bot/pull/31) | Nguồn trong chat; bỏ lượt dựa trên tài liệu không còn được xem |
| 05 | [#32](https://github.com/MegaKorea/lavian_bot/pull/32) | Nạp file thành đoạn, lịch quét |
| 06 | [#33](https://github.com/MegaKorea/lavian_bot/pull/33) | Worker, hàng đợi `documents`, báo kết quả |

Khác hoặc thêm so với bản thiết kế được duyệt (đã ghi ở Changelog của DESIGN-002):

- File chia ra quá 10.000 đoạn bị từ chối `too_long`, trước khi tốn phí embedding.
- Soft limit của việc nạp là `T`+90, hard là `T`+150 (trước là 60 và 120).
- Sheet ẩn của XLSX bị bỏ qua, chờ người dùng xác nhận.
- Báo cáo lỗi của bản thay nói rõ bản cũ vẫn đang được dùng.

Test chập chờn đã sửa, ghi ở `spec/HOTFIXES.md`: thời hạn quá hẹp trong `test_chat.py`, đọc bảng không có thứ tự trong `tests/db/documents.py`, tìm số trùng mốc thời gian trong log.

## File thay đổi

| Thao tác | Đường dẫn từ gốc | Thay đổi và lý do |
|---|---|---|
| Thêm | `lavian-bot/src/lavian/knowledge/` | Đọc, chia, nạp, tìm và quản lý tài liệu |
| Thêm | `lavian-bot/src/lavian/worker/telegram_files.py`, `lavian-bot/src/lavian/bot/document_keyboards.py`, `document_texts.py` | Tải file, báo kết quả |
| Thêm | `lavian-bot/src/lavian/agent/citations.py`, `answer_check.py` | Đọc và kiểm dấu nguồn |
| Sửa | `lavian-bot/src/lavian/agent/`, `bot/`, `worker/`, `memory/short_term.py`, `i18n/catalog.py`, `core/config.py`, `db/models.py` | Nối tài liệu vào phần có sẵn |
| Sửa | `spec/design/DESIGN-002.md`, `spec/adr/ADR-011.md`, `ADR-014.md`, `spec/tasks/TASK-002-*.md`, `spec/HOTFIXES.md` | Làm rõ thiết kế, ghi review và bằng chứng |

Danh sách đầy đủ nằm trong diff của từng PR.

## Xác minh và bàn giao

- Task 06 tại máy: 6843 passed, 670 skipped, 40 xfailed. Ruff, format, mypy đạt. Test `db` chỉ chạy trên CI: `compose` 461 passed, không bỏ qua ca nào.
- Chưa chạy gì với embedding thật, model thật hay Telegram thật. Chưa có test nào chạy tới lúc Celery áp soft/hard limit trên pool prefork của Linux.
- TASK-002-12 viết dở: chỉ có một phần văn bản tài liệu mẫu, commit `5630a09` trên nhánh `feat/task-002-12-answer-eval`, chỉ nằm ở máy dev.
- Bước tiếp theo: TASK-002-07, rồi 14, 08, 11; làm tiếp 12; cuối cùng 13 (cần dịch vụ thật và người dùng đồng ý trả phí).
