# Hotfix log (XS/S changes that skipped the gates)

| Date | Tier | Description | Files | Test |
|------|------|-------------|-------|------|
| 2026-12-19 | lavian-bot | TASK-001-06: mục cache danh tính thiếu khoá được coi là miss; DB timeout không còn bị ghi nhầm là lỗi cache và đọc DB hai lần | `src/lavian/identity/service.py`, `tests/identity/test_service.py` | `test_cache_entry_with_missing_key_is_a_miss`, `test_database_timeout_is_raised_once_and_not_logged_as_cache_error` |
| 2026-12-21 | lavian-bot | TASK-001-20: "jangan disimpan" + nơi lưu có hậu tố -nya/-ku/-mu hoặc đi sau "dalam" không còn bị coi là yêu cầu quên | `src/lavian/memory/long_term/sensitive.py`, `tests/core/data/do_not_remember.json` | `test_ac14_ac22_do_not_remember_table` (14 ca `storage-3`) |
| 2026-12-25 | lavian-bot | Test thời hạn gọi model đôi khi trượt trên Windows vì sai số làm tròn (30.0000000000005 > 30); mã không đổi | `tests/llm/test_litellm_gateway.py` | `test_sends_messages_limits_and_credentials` |
| 2026-12-26 | lavian-bot | Test hàng đợi chậm đôi khi trượt khi máy bận vì tin thứ hai phải xong trong 0,4 giây; nay là 3 giây, mã không đổi | `tests/bot/test_chat.py` | `test_ac10_slow_broker_delays_nobody` |
| 2026-12-28 | lavian-bot | Hai test kiểm log đôi khi trượt vì tìm số "3201", có thể trùng phần micro giây của mốc thời gian; nay tìm 8 chữ số, mã không đổi | `tests/worker/test_tasks.py`, `tests/memory/test_extraction.py` | `test_ac18_logs_hold_no_content` |
| 2026-12-28 | lavian-bot | Hai test thời hạn của chat đôi khi trượt khi máy bận vì chỉ chừa 0,4–0,8 giây; nay chừa nhiều hơn, điều kiện và mã không đổi | `tests/bot/test_chat.py` | `test_ac17_deadline_covers_all_model_calls_of_a_turn` |
| 2026-12-28 | lavian-bot | Một test nạp tài liệu trượt trên PostgreSQL vì đọc bảng không có thứ tự; nay đọc theo mã tài liệu, mã của bot không đổi | `tests/db/documents.py` | `test_document_is_not_ready_in_the_place_of_a_newer_replacement` |
