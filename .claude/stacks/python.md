# Stack: python (Python 3.11+ bot/service)

## Toolchain
| Step | Command (inside the tier) |
|------|------|
| install | `uv sync` (or `pip install -e ".[dev]"` if no `uv.lock`) |
| format | `uv run ruff format .` |
| lint | `uv run ruff check .` |
| typecheck | `uv run mypy src` (or `pyright`) |
| test | `uv run pytest -q` |
| run (dev) | per `pyproject.toml` scripts / README |

## Architecture conventions
- `src/<package>/`: `handlers/` (aiogram / python-telegram-bot / FastAPI webhook routes) → `services/` → `repositories/`;
  `config.py` with pydantic-settings, loaded once.
- async I/O end to end; no blocking calls (`requests`, `time.sleep`) inside async handlers.
- Type hints everywhere; dataclasses / pydantic models for payloads.

## Testing
- pytest + pytest-asyncio; fake bot client / respx for HTTP; no real tokens.
- Test names cite ACs: `test_ac2_start_shows_menu`.

## Implement checklist
- [ ] Payload validated with pydantic at the boundary
- [ ] New settings in `config.py` and `.env.example`
- [ ] Duplicate update handling is idempotent
- [ ] ruff, mypy, pytest green

## Review checklist
- [ ] Scope matches the TASK
- [ ] No secrets in code/logs/tests; no `print` debugging left
- [ ] No sync blocking in async paths; exceptions handled and mapped to safe replies
