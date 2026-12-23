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

Tại máy: pytest 4654 đạt, 251 bỏ qua vì không có PostgreSQL, 40 xfail. Ruff, mypy và spec lint đạt. CI chưa chạy.

## Việc còn lại

- Chờ CI của PR rồi validate 21.
- Bộ injection của task 23 vẫn cần người đọc (AC-28), vì đây là kiểm tra an toàn, không phải ngôn ngữ.
