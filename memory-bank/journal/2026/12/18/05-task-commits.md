# 18/12/2026 · 05 · Lưu công việc REQ-001 theo task

Codex · [Nhật ký ngày](README.md) · [Tiến độ REQ-001](../../../../requirements/REQ-001.md)

Người dùng yêu cầu commit phần đang làm dở. Giữ nguyên trạng thái nghiệm thu và tách lịch sử hai repo. Chưa push hoặc tạo PR mới.

- Repo gốc trên nhánh `codex/req-001-specs` nối tiếp `cd7691d` của PR #1. Tài liệu BA và REQ ở `c1b5a33`, thiết kế và 10 ADR ở `52c88dc`, mục lục ở `22876eb`. Commit `5c1541b` chỉ xóa khoảng trắng cuối dòng trong ADR-010, REQ-001 và TASK-001-01.
- Repo `lavian-bot/` trên nhánh `codex/req-001` lưu 66 file sẵn có trong 11 commit. Chỉ có `.env.example` làm mẫu. Repo chưa có remote.
- Dấu “—” nghĩa là chưa có commit mã riêng cho task đó. Một commit có thể chỉ thực hiện một phần task. Bốn test plan được lưu cùng đặc tả 01, 06, 20 và 21. README ứng dụng thuộc commit scaffold, gồm cả hướng dẫn polling.

| Task | Repo gốc | Repo Python |
|---|---|---|
| TASK-001-01 | 5d28fd7 | 4f9ae85 |
| TASK-001-02 | 1d207c9 | affea2e |
| TASK-001-03 | aa8370c | f95a8cb |
| TASK-001-04 | 7ea4841 | 29aa549 |
| TASK-001-05 | d860a2c | 3e41b1f |
| TASK-001-06 | f8ca74c | 34bbdca |
| TASK-001-07 | f545b79 | — |
| TASK-001-08 | f6181ba | — |
| TASK-001-09 | 6159c91 | — |
| TASK-001-10 | 76ce5e1 | 81bae3c |
| TASK-001-11 | a1e4b2a | — |
| TASK-001-12 | 9f5f25c | — |
| TASK-001-13 | fc449b5 | 2a8122a |
| TASK-001-14 | 2e662e3 | — |
| TASK-001-15 | a8c0921 | 1ba882a |
| TASK-001-16 | 43262c5 | 420a39a |
| TASK-001-17 | 7e8d010 | — |
| TASK-001-18 | 07a8cf9 | — |
| TASK-001-19 | 913a677 | — |
| TASK-001-20 | 8b70132 | — |
| TASK-001-21 | 9087528 | 48dc90d |
| TASK-001-22 | f16c517 | — |
| TASK-001-23 | e6da2d1 | — |
| TASK-001-24 | f139e1b | — |
| TASK-001-25 | abf70bf | — |

## Tra cứu và kiểm tra

Xem file của từng commit bằng `git show --stat <hash>` ở đúng repo. Đối chiếu danh sách bằng `git diff --name-status cd7691d..5c1541b` và `git -C lavian-bot ls-tree -r --name-only 1ba882a`.

Đã chạy `python -m pytest -q -m "not db and not llm_eval" --tb=short` trong môi trường ảo của bot. 295 đạt, 5 không được chọn. Một test timeout thất bại kèm lỗi dọn fixture, xem [LLM-001](../../../../issues/LLM-001.md). Kiểm tra khoảng trắng của hai repo đạt sau khi dọn ba dòng tài liệu.

Đã sửa `memory-bank/current.md`, `memory-bank/issues/LLM-001.md` và `memory-bank/journal/2026/12/18/README.md`, thêm `memory-bank/journal/2026/12/18/05-task-commits.md`. Chưa sửa logic ứng dụng.
