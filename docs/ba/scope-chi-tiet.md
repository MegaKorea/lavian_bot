# Scope chi tiết — LAVIAN-BOT (theo module & giai đoạn)

> Trạng thái: **đề xuất, chưa xác nhận**. Ngày: 2026-12-18.
> Bổ sung cho `docs/ba/phan-tich-yeu-cau-tong-the.md` (persona, yêu cầu phi chức năng, ràng buộc Telegram).
> Mỗi module chức năng (M1–M9) được đặc tả bằng một REQ; module nền tảng (P) làm qua `/devops` + ADR.

---

## 1. Bản đồ module

```
                    ┌──────────────── Telegram (BotFather bot) ────────────────┐
                    │      Chat riêng 1-1              Nhóm Telegram            │
                    └───────────────┬──────────────────────────┬───────────────┘
                                    │                          │
             ┌──────────────────────▼──────────┐   ┌───────────▼─────────────┐
             │ M2 Hội thoại (chat riêng)       │   │ M8 Tương tác nhóm        │
             └──────────────┬──────────────────┘   └───────────┬─────────────┘
                            └────────────┬─────────────────────┘
                                         ▼
          ┌─────────────────── Trợ lý AI (điều phối) ───────────────────┐
          │  hiểu ý định → chọn công cụ → trả lời, luôn theo quyền M1   │
          └──┬──────────┬───────────┬────────────┬───────────┬──────────┘
             ▼          ▼           ▼            ▼           ▼
        M3 Bộ nhớ  M4 Tri thức  M5 Dữ liệu   M6 Công việc  M7 Báo cáo
                   (tài liệu)   nghiệp vụ
             └──────────┴───────────┴────────────┴───────────┘
                                         ▲
          M1 Danh tính & phân quyền ─────┤──── M9 Quản trị (admin)
                                         ▲
          P  Nền tảng: AI gateway · lịch/tác vụ nền · nhật ký · giám sát · triển khai
```

---

## 2. Module chức năng

Ký hiệu ưu tiên: **Must** = bắt buộc cho giai đoạn đó · **Should** = nên có · **Could** = làm nếu còn thời gian.

### M1 — Danh tính & phân quyền  → REQ-001 (cơ bản), REQ-007 (nâng cao)
| Tính năng | Ưu tiên | REQ |
|---|---|---|
| Nhân viên bấm Start → chờ admin duyệt | Must | 001 |
| Duyệt / khoá / mở khoá nhân viên | Must | 001 |
| Hồ sơ nhân viên: họ tên, bộ phận, chức danh, vai trò, quản lý trực tiếp | Must | 001 |
| Vai trò mặc định: nhân viên · quản lý · giám đốc · quản trị viên | Must | 001 |
| Cây tổ chức (bộ phận cha–con, ai quản lý ai) — dùng cho giao việc & báo cáo | Should | 001/004 |
| Phạm vi dữ liệu theo vai trò/bộ phận (ai được xem tài liệu nào, số liệu nào) | Must | 002/003 |
| Nhập danh sách nhân sự hàng loạt (file Excel) | Could | 007 |
| Mã mời / đối chiếu số điện thoại thay cho duyệt tay | Could | 007 |

### M2 — Hội thoại chat riêng  → REQ-001
| Tính năng | Ưu tiên |
|---|---|
| Trả lời tiếng Việt tự nhiên, chỉ báo "đang soạn" ≤ 3s | Must |
| Hiểu câu hỏi nối tiếp trong phiên; /new để bắt đầu phiên mới; phiên hết sau 30 phút im lặng | Must |
| Menu lệnh: /start /help /new /memory /forget (+ lệnh admin) | Must |
| Xử lý input không hỗ trợ (ảnh, file, voice, sticker, tin quá dài) | Must |
| Không bịa số liệu khi chưa có nguồn | Must |
| Hạn mức sử dụng theo người; xử lý AI lỗi/chậm | Must |
| Nút bấm nhanh (inline keyboard) cho thao tác lặp lại | Should |
| Nhận tin thoại → chuyển thành chữ | Could (giai đoạn sau) |

### M3 — Bộ nhớ nhân viên  → REQ-001
| Tính năng | Ưu tiên |
|---|---|
| Bộ nhớ ngắn hạn: ngữ cảnh trong phiên | Must |
| Bộ nhớ dài hạn cá nhân: thông tin công việc, sở thích trả lời, dự án đang làm | Must |
| /memory xem & xoá từng mục; /forget xoá toàn bộ | Must |
| Không lưu dữ liệu nhạy cảm (mật khẩu, số thẻ, CCCD); tôn trọng "đừng nhớ điều này" | Must |
| Cách ly tuyệt đối bộ nhớ giữa các nhân viên | Must |
| Tóm tắt các cuộc trò chuyện cũ thành ghi nhớ (bot "nhớ đã bàn gì tuần trước") | Should |
| Bộ nhớ cấp nhóm/bộ phận (quy ước chung của team) | Could → REQ-006 |

### M4 — Tri thức doanh nghiệp (tài liệu)  → REQ-002
| Tính năng | Ưu tiên |
|---|---|
| Admin nạp tài liệu: PDF, DOCX, XLSX, TXT/MD (qua Telegram gửi file hoặc trang admin) | Must |
| Gắn phạm vi cho tài liệu: toàn công ty / bộ phận / vai trò | Must |
| Trả lời dựa trên tài liệu, **có trích nguồn** (tên tài liệu, mục/trang) | Must |
| Nói "không tìm thấy trong tài liệu" thay vì bịa | Must |
| Cập nhật phiên bản / xoá tài liệu → câu trả lời dùng bản mới | Must |
| Đồng bộ tự động từ Google Drive / SharePoint / Notion | Could |
| Nhân viên đánh giá câu trả lời (👍/👎) để cải thiện | Should |

### M5 — Truy vấn dữ liệu nghiệp vụ  → REQ-003
| Tính năng | Ưu tiên |
|---|---|
| Kết nối **chỉ đọc** tới cơ sở dữ liệu/hệ thống nghiệp vụ (ERP/CRM/kế toán…) | Must |
| Danh mục chỉ số được phép hỏi (doanh thu, đơn hàng, tồn kho, công nợ, KPI…) do doanh nghiệp định nghĩa | Must |
| Hỏi bằng tiếng Việt → trả số liệu, kèm giải thích cách tính & thời gian dữ liệu | Must |
| Lọc dữ liệu theo quyền (trưởng bộ phận chỉ thấy bộ phận mình) | Must |
| Không bao giờ sửa/xoá dữ liệu nghiệp vụ | Must |
| Kết quả dạng bảng ngắn; nhiều dòng → gửi file Excel | Should |
| Biểu đồ (ảnh) cho xu hướng theo thời gian | Should |
| Nhật ký kiểm toán: ai đã hỏi loại số liệu nào | Must |

### M6 — Giao việc & theo dõi công việc  → REQ-004
| Tính năng | Ưu tiên |
|---|---|
| Tạo việc bằng câu tự nhiên: "Giao Lan làm báo giá ABC trước thứ 6" | Must |
| Việc gồm: tiêu đề, mô tả, người giao, người nhận, hạn, ưu tiên, trạng thái | Must |
| Người nhận được thông báo, bấm Nhận / Từ chối (kèm lý do) | Must |
| Cập nhật trạng thái: đang làm / chờ / xong; ghi chú tiến độ | Must |
| "Việc của tôi", "Việc tôi đã giao", "Việc của team" (quản lý) | Must |
| Nhắc trước hạn & báo quá hạn cho người nhận và người giao | Must |
| Quy tắc giao việc: chỉ giao cho cấp dưới/cùng bộ phận (theo cây tổ chức) | Should |
| Việc lặp lại (hằng tuần, hằng tháng) | Could |
| Đính kèm file vào việc | Could |
| Đồng bộ với công cụ ngoài (Jira, Trello, Google Calendar) | Could |

### M7 — Báo cáo  → REQ-005
| Tính năng | Ưu tiên |
|---|---|
| Báo cáo theo yêu cầu: "Báo cáo doanh thu tuần này của chi nhánh HCM" | Must |
| Báo cáo định kỳ: chọn mẫu, lịch (ngày/tuần/tháng), người nhận (người/nhóm) | Must |
| Báo cáo công việc: tổng hợp việc xong/trễ/đang làm theo người & bộ phận | Must |
| Nhân viên gửi báo cáo cuối ngày cho quản lý qua bot (bot nhắc, thu thập, tổng hợp) | Should |
| Định dạng: tin nhắn tóm tắt + file đính kèm (Excel/PDF) khi dài | Should |
| Người nhận chỉ thấy số liệu thuộc quyền của họ | Must |
| Bật/tắt, tạm dừng, xem lịch sử các báo cáo đã gửi | Should |

### M8 — Tương tác trong nhóm Telegram  → REQ-006
| Tính năng | Ưu tiên |
|---|---|
| Admin thêm bot vào nhóm và liên kết nhóm với bộ phận/dự án | Must |
| Bot chỉ trả lời khi được @nhắc, được trả lời, hoặc dùng lệnh | Must |
| Trong nhóm, bot chỉ dùng dữ liệu mà **cả nhóm** được phép xem | Must |
| Giao việc ngay trong nhóm (@Lan làm …) và thông báo tiến độ vào nhóm | Must |
| Nhắc việc / gửi báo cáo định kỳ vào nhóm | Must |
| Bỏ qua nhóm chưa được liên kết (bot không trả lời ở nhóm lạ) | Must |
| Tóm tắt thảo luận nhóm ("tóm tắt 2 giờ qua") — cần tắt privacy mode | Could |
| Thăm dò ý kiến / điểm danh | Could |

### M9 — Quản trị (admin)  → REQ-007
| Tính năng | Ưu tiên |
|---|---|
| Trang web quản trị: nhân viên, vai trò, bộ phận, nhóm Telegram | Should |
| Quản lý tài liệu tri thức & phạm vi | Should |
| Quản lý nguồn dữ liệu & danh mục chỉ số | Should |
| Quản lý lịch báo cáo | Should |
| Thống kê sử dụng, chi phí AI theo người/bộ phận, đặt hạn mức | Should |
| Tra cứu nhật ký kiểm toán | Must (khi có M5) |

> Trước khi có web admin, mọi thao tác admin làm bằng lệnh Telegram dành riêng cho quản trị viên.

---

## 3. Nền tảng (P) — không có REQ riêng, làm qua `/devops` + ADR
| Hạng mục | Nội dung |
|---|---|
| P1 Hạ tầng dev | Repo code (tier), Docker Compose: PostgreSQL + pgvector, Redis; file `.env.example` |
| P2 Kết nối Telegram | Bot BotFather, nhận tin qua webhook (prod) / polling (dev) |
| P3 AI gateway | Một cổng gọi model (LiteLLM): đổi model, giới hạn chi phí, retry, timeout |
| P4 Tác vụ nền & lịch | Hàng đợi (Celery) cho nạp tài liệu, gửi báo cáo, nhắc việc; lịch định kỳ |
| P5 Quan sát | Log có cấu trúc (không chứa nội dung chat), theo dõi lỗi, chi phí token |
| P6 CI/CD & triển khai | Test tự động, build image, môi trường staging + production, sao lưu DB |

---

## 4. Đề xuất cấu trúc code (để architect xác nhận bằng ADR)

**Một tier Python** `lavian-bot` cho bot + API + worker (dùng chung model dữ liệu, dễ làm ở giai đoạn đầu);
thêm tier `lavian-admin` (React) khi làm REQ-007.

```
lavian-bot/            (tier, stack: python)
  bot/         Telegram adapter: handlers, lệnh, bàn phím, gửi tin có xếp hàng
  api/         FastAPI: webhook Telegram, API cho admin
  agent/       Đồ thị điều phối AI (router → công cụ → trả lời)
  memory/      Bộ nhớ ngắn hạn (Redis) + dài hạn (Postgres/pgvector)
  identity/    Nhân viên, vai trò, bộ phận, phân quyền
  knowledge/   Nạp & tìm kiếm tài liệu (M4)
  dataquery/   Truy vấn dữ liệu nghiệp vụ chỉ đọc (M5)
  tasks/       Giao việc (M6)
  reports/     Báo cáo (M7)
  groups/      Logic nhóm (M8)
  llm/         Cổng gọi model (LiteLLM)
  worker/      Celery tasks & lịch
  core/        Cấu hình, nhật ký, kiểm toán, hạn mức
  db/          Model SQLAlchemy + migration
  tests/
```

---

## 5. Lộ trình theo giai đoạn

| Giai đoạn | Nội dung | Kết quả nghiệm thu |
|---|---|---|
| **0 — Nền tảng** | P1, P2, P3 (tối thiểu) | Bot trả lời "pong" qua Telegram; DB + Redis chạy local |
| **1 — MVP trợ lý** | REQ-001 (M1 cơ bản, M2, M3) → REQ-002 (M4) | Nhân viên được duyệt chat, bot nhớ họ, trả lời theo tài liệu công ty có trích nguồn |
| **2 — Cộng tác** | REQ-004 (M6) → REQ-006 (M8) + P4 | Giao/nhận/nhắc việc trong chat riêng và nhóm |
| **3 — Dữ liệu & báo cáo** | REQ-003 (M5) → REQ-005 (M7) | Hỏi số liệu theo quyền; báo cáo tự gửi theo lịch |
| **4 — Quản trị & mở rộng** | REQ-007 (M9), P5, P6 hoàn chỉnh | Web admin, thống kê chi phí, triển khai production |

Lý do xếp M5 (dữ liệu nghiệp vụ) ở giai đoạn 3: cần doanh nghiệp cung cấp thông tin hệ thống dữ liệu, danh mục chỉ số
và quy tắc phân quyền — thường mất thời gian chuẩn bị; có thể chuẩn bị song song từ giai đoạn 1.

---

## 6. Thông tin cần doanh nghiệp chuẩn bị sớm
1. Danh sách nhân sự, bộ phận, ai quản lý ai (cho M1).
2. Bộ tài liệu nội bộ đầu tiên (quy trình, chính sách, FAQ) và phạm vi của từng tài liệu (cho M4).
3. Dữ liệu nghiệp vụ nằm ở đâu (ERP/CRM/phần mềm kế toán/Google Sheets…), loại CSDL, có bản sao chỉ đọc không (cho M5).
4. 10–20 câu hỏi số liệu hay gặp nhất và 3–5 mẫu báo cáo hiện đang làm tay (cho M5, M7).
5. Quy trình giao việc hiện tại (dùng công cụ gì, trạng thái nào) (cho M6).
6. Chính sách dữ liệu: được phép gửi dữ liệu tới nhà cung cấp AI nước ngoài hay không.
