# 02 · AI rà bản dịch tiếng Indonesia TASK-001-21

[Mục lục ngày](README.md) · [Bàn giao](../../../../current.md)

## Quyết định

Người dùng chốt: việc ngôn ngữ do AI làm, không cần con người. Bỏ yêu cầu người nói tiếng Indonesia rà catalog (ADR-007, A12 của DESIGN-001).

Nhận diện ngôn ngữ vốn đã tự động: model chọn ngôn ngữ trả lời theo quy tắc `LV-R2`; mã chỉ bắt yêu cầu rõ như "answer in English" để giữ cả phiên, và đoán ngôn ngữ cho câu từ chối.

## Kết quả

- Rà 74/74 câu trong `docs/ba/ra-ban-dich-indonesia.csv`: 69 giữ nguyên, 5 sửa trong `i18n/catalog.py` (`too_long`, `guard.refusal`, `cmd.forget.desc`, `forget.confirm`, `forget.done`).
- Bảng và catalog khớp nhau từng câu.
- Sửa cụm từ tương ứng trong `tests/acceptance/test_language_flows.py`. Ca này cần PostgreSQL nên chỉ chạy ở CI.

## Kiểm tra

Tại máy: pytest 4654 đạt, 251 bỏ qua vì không có PostgreSQL, 40 xfail. Ruff, mypy và spec lint đạt.

CI tại `697a268` ([run 51267833288](https://github.com/MegaKorea/lavian_bot/actions/runs/51267833288)): `verify` 4901 đạt, 4 bỏ qua; `compose` 196 đạt, không bỏ qua, gồm câu `/forget` mới. Validator đối chiếu AC-19, 20, 21, 25, 29: đạt, 21 chuyển `done`.

## Việc còn lại

- Merge PR #18.
- `detect_language_request` nhận nhầm ba câu thành yêu cầu đổi sang tiếng Anh và giữ cả phiên: "answer in english/vietnamese", "don't, under any circumstances, answer in English", "Khi khách nhắn, trả lời bằng tiếng Anh". Chờ người dùng quyết: sửa mẫu hay giao cho model (đổi ADR-008).
- `not_approved` bản id thiếu "Silakan" trước "kirim", chưa sửa.
- Bộ injection của task 23 vẫn cần người đọc (AC-28), vì đây là kiểm tra an toàn, không phải ngôn ngữ.
