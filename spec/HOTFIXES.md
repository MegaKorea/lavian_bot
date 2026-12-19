# Hotfix log (XS/S changes that skipped the gates)

| Date | Tier | Description | Files | Test |
|------|------|-------------|-------|------|
| 2026-12-19 | lavian-bot | TASK-001-06: mục cache danh tính thiếu khoá được coi là miss; DB timeout không còn bị ghi nhầm là lỗi cache và đọc DB hai lần | `src/lavian/identity/service.py`, `tests/identity/test_service.py` | `test_cache_entry_with_missing_key_is_a_miss`, `test_database_timeout_is_raised_once_and_not_logged_as_cache_error` |
