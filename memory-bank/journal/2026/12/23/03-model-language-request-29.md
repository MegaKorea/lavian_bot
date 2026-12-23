# 03 · Model tự nhận ra yêu cầu đổi ngôn ngữ TASK-001-29

[Mục lục ngày](README.md) · [Bàn giao](../../../../current.md) · [Đặc tả](../../../../../spec/tasks/TASK-001-29.md)

## Quyết định

Mẫu cứng `detect_language_request` nhận nhầm "Khi khách nhắn, trả lời bằng tiếng Anh" và vài câu khác, rồi giữ tiếng Anh cả phiên. Người dùng chốt giao hẳn cho model (ADR-008).

## Kết quả

- Model gọi công cụ `set_reply_language` khi hiểu nhân viên muốn đổi ngôn ngữ. Chat handler lưu lựa chọn vào phiên sau khi gửi câu trả lời.
- Chỉ tin hiện tại được tính. Mục nhớ và tin cũ không bao giờ đổi ngôn ngữ của phiên.
- Đã xóa mẫu cứng, không có mẫu dự phòng. `guess_language` còn lại cho câu từ chối của guard và eval.
- Tin thường không tốn thêm lượt gọi. Lượt đổi ngôn ngữ tốn thêm một lượt.

| Loại | File |
|---|---|
| Mã | `agent/tools/reply_language.py` (mới), `agent/{graph,context,runner,prompts,guard}.py`, `agent/tools/registry.py`, `bot/handlers/chat.py`, `i18n/detect.py`, `.env.example` |
| Test | `tests/agent/`, `tests/bot/test_chat.py`, `tests/i18n/test_detect.py`, `tests/acceptance/`, `tests/llm_eval/` |
| Đặc tả | ADR-008, DESIGN-001, TASK-001-29, ghi chú ở TASK-001-21 và TEST-001-21 |

## Kiểm tra

- Tại máy: pytest 4740 đạt, 251 bỏ qua (đa số vì không có PostgreSQL), 40 xfail. Ruff, mypy và spec lint đạt.
- `tests/acceptance` trên SQLite thay thế: 125 đạt, chạy trước khi sửa góp ý review.
- Review độc lập: vòng 1 CHANGES NEEDED (một lỗi major ở quy tắc cho model), vòng 2 APPROVED.
- CI tại `5ccec90` ([run 51279394426](https://github.com/MegaKorea/lavian_bot/actions/runs/51279394426)): `verify` 4987 đạt, 4 bỏ qua; `compose` với PostgreSQL và Redis thật 196 đạt, không bỏ qua.
- Validator: đạt phần server của AC-19, chuyển `done`.
- **Chưa chạy:** model thật. Test chỉ chứng minh phần server; model có gọi đúng lúc hay không phải chờ eval của TASK-001-17.

## Việc còn lại

- Chạy eval của TASK-001-17 để biết model có nhận đúng yêu cầu đổi ngôn ngữ không.
- `session_lang_set` trong log cho biết model đã chọn, không chắc đã lưu được vào phiên.
- Giới hạn nằm trong đặc tả: gửi câu trả lời lỗi hoặc lượt gọi thứ hai lỗi thì ngôn ngữ không được lưu, nhân viên nhắn lại.
