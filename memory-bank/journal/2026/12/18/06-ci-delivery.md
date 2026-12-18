# 18/12/2026 · 06 · Đưa REQ-001 lên GitHub và thiết lập CI/CD

[Nhật ký ngày](README.md) · Codex · [PR #1](https://github.com/MegaKorea/lavian_bot/pull/1) · [PR #2](https://github.com/MegaKorea/lavian_bot/pull/2) · [PR #3](https://github.com/MegaKorea/lavian_bot/pull/3)

Theo yêu cầu của người dùng, dùng một repo công khai MegaKorea/lavian_bot. PR #1 là Memory Bank, PR #2 là đặc tả. PR #3 đưa mã vào thư mục `lavian-bot/`. Commit hợp nhất `ad60fb4` giữ nguyên cây 66 file từ `1ba882a` và đủ 11 commit Python. Metadata Git cũ được giữ ở máy phát triển trong `.git/lavian-bot-original.git`. Dùng Git từ thư mục gốc cho các phiên sau.

| File hoặc nhóm file | Thao tác |
|---|---|
| `lavian-bot/` | Nhập cây mã nguồn. Xem danh sách bằng `git diff --name-only ad60fb4^1 ad60fb4`. |
| `lavian-bot/src/lavian/db/engine.py`, `lavian-bot/src/lavian/llm/litellm_gateway.py`, `lavian-bot/tests/llm/test_litellm_gateway.py` | Sửa [kiểm tra tĩnh](../../../../issues/CHECKS-001.md) và [test timeout](../../../../issues/LLM-001.md). |
| `.github/workflows/ci-cd.yml` | Thêm kiểm tra spec, Ruff, mypy, pytest với PostgreSQL và build wheel. |
| `AGENTS.md`, `CLAUDE.md`, `memory-bank/README.md` | Cập nhật hướng dẫn làm việc trong một repo. |
| `memory-bank/current.md`, `memory-bank/requirements/REQ-001.md`, `memory-bank/issues/LLM-001.md`, `memory-bank/issues/CHECKS-001.md`, `memory-bank/journal/2026/12/18/README.md`, `memory-bank/journal/2026/12/18/06-ci-delivery.md` | Cập nhật bàn giao, hồ sơ lỗi và nhật ký. |

Kiểm tra local đạt với spec lint, Ruff, mypy và pytest loại trừ db và llm_eval. [GitHub Actions](https://github.com/MegaKorea/lavian_bot/actions/workflows/ci-cd.yml) chạy cả test DB, bỏ qua đánh giá cần gọi LLM thật. Sau khi push lên main thành công, tải wheel ở phần Artifacts của lần chạy tương ứng trong 30 ngày. Chưa có máy chủ đích để vận hành bot.
