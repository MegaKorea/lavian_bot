# 18/12/2026 · 04 · Chuẩn bị PR tài liệu

Codex · [Nhật ký ngày](README.md) · Nhánh `codex/memory-bank-and-coding-standards` → `main`

Người dùng yêu cầu cập nhật Memory Bank trước khi mở PR. PR tập hợp nhật ký, mẫu tài liệu và hướng dẫn Codex, Claude Code từ các phiên trước. Chỉ chọn phần hướng dẫn liên quan trong CLAUDE.md để giữ riêng bản mô tả dự án đang soạn.

| Thao tác | File trong phiên này | Mục đích |
|---|---|---|
| Sửa | `memory-bank/README.md`, `memory-bank/current.md` | Ghi phạm vi bàn giao và cách tra đường dẫn cục bộ |
| Sửa | `memory-bank/features/REQ-001/setname.md`, `memory-bank/requirements/REQ-001.md` | Tránh liên kết GitHub tới mã và đặc tả chưa xuất bản |
| Sửa | `memory-bank/issues/LLM-001.md`, `memory-bank/issues/CHECKS-001.md` | Giữ đường dẫn nguồn để tái hiện lỗi tại máy phát triển |
| Sửa | `memory-bank/journal/2026/12/18/README.md` | Thêm phiên vào bảng ngày |
| Thêm | `memory-bank/journal/2026/12/18/04-docs-pr.md` | Ghi phạm vi và cách kiểm tra |

Kiểm tra trên nội dung đã chọn để commit bằng `git diff --cached --check`, đối chiếu hai mục Coding standards và đích liên kết Markdown. Phiên này chỉ thay đổi tài liệu, không chạy lại test ứng dụng. Repo con chưa có remote. Không đưa mã bot, tài liệu BA, đặc tả đang soạn hay cấu hình tier vào PR này.
