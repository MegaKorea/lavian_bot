"""Loading files from Telegram and reporting results (REQ-002 AC-2, 3, 17, 20 and 22)."""

import asyncio
import logging
import tempfile
import traceback
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from lavian.core.logging import configure_logging
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import EmployeeStatus, Principal, Role
from lavian.knowledge.ingestion import IngestOutcome
from lavian.knowledge.parsing.reader import Rejected
from lavian.knowledge.types import DocumentFormat, DocumentScope, RejectReason, Scope
from lavian.worker import telegram_files
from lavian.worker.telegram_files import (
    MAX_FILE_BYTES,
    DocumentReporter,
    DownloadFailed,
    TelegramFiles,
    close_bot,
    create_bot,
)
from tests.worker.telegram_api import FILE_ID, NO_PREVIEW, TOKEN, refusal, telegram_server

TITLE = "Bảng lương ban giám đốc"
FILE_URL = f"https://api.telegram.org/file/bot{TOKEN}/documents/file_1.pdf"


@pytest.fixture
def telegram():
    with telegram_server() as api:
        yield api


@pytest.fixture
async def bot(settings, telegram):
    bot = create_bot(settings)
    yield bot
    await close_bot(bot)
    assert bot.request._client.is_closed


@pytest.fixture
def files(bot):
    return TelegramFiles(bot)


async def test_ac17_file_is_only_in_memory(files, telegram, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    telegram.file = b"%PDF-1.7 content"
    assert await files.fetch(FILE_ID) == b"%PDF-1.7 content"
    # In particular no `getUpdates`, which would take updates from the process of the bot.
    assert telegram.calls == ["getFile", "download"]
    # Also the current directory.
    assert list(tmp_path.rglob("*")) == []


async def test_largest_file_is_accepted(files, telegram):
    telegram.file, telegram.file_size = b"x" * MAX_FILE_BYTES, MAX_FILE_BYTES
    assert len(await files.fetch(FILE_ID)) == MAX_FILE_BYTES


@pytest.mark.parametrize("known_from", ["getFile", "download", "refusal"])
async def test_ac3_file_above_20_mb_is_rejected(files, telegram, known_from):
    if known_from == "refusal":
        telegram.failures["getFile"] = refusal(400, "Bad Request: file is too big")
    elif known_from == "getFile":
        telegram.file_size = MAX_FILE_BYTES + 1
    else:
        telegram.file = b"x" * (MAX_FILE_BYTES + 1)
    with pytest.raises(Rejected) as rejected:
        await files.fetch(FILE_ID)
    assert rejected.value.reason == RejectReason.TOO_LARGE
    assert ("download" in telegram.calls) == (known_from == "download")


FAILURES = {
    "wrong token": ("getFile", refusal(401, "Unauthorized")),
    "unknown file": ("getFile", refusal(400, "Bad Request: wrong file_id")),
    "expired link": ("download", refusal(404, f"no file at {FILE_URL}")),
    "not json": ("download", httpx.Response(500, text=f"error at {FILE_URL}")),
    "no connection": ("download", httpx.ConnectError(f"cannot reach {FILE_URL}")),
    "timeout": ("download", httpx.ReadTimeout(f"no answer from {FILE_URL}")),
    "other error": ("download", ValueError(f"broken {FILE_URL}")),
}


@pytest.mark.parametrize(("call", "failure"), FAILURES.values(), ids=FAILURES)
async def test_ac20_failed_download_does_not_reveal_the_token(
    files, telegram, call, failure, log_capture
):
    configure_logging("DEBUG")
    logging.getLogger().addHandler(log_capture)
    messages = []

    class Unfiltered(logging.Handler):
        def emit(self, record):
            messages.append(self.format(record))

    unfiltered = Unfiltered()
    libraries = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    for library in libraries:
        library.addHandler(unfiltered)
    telegram.failures[call] = failure
    try:
        with pytest.raises(DownloadFailed) as error:
            await files.fetch(FILE_ID)
    finally:
        for library in libraries:
            library.removeHandler(unfiltered)
    assert error.value.__context__ is None
    [record] = [r for r in log_capture.records if r["event"] == "documents.download_failed"]
    assert record["error_type"] == str(error.value)
    shown = "\n".join([log_capture.text, *messages, *traceback.format_exception(error.value)])
    assert TOKEN not in shown


async def test_ac20_successful_download_does_not_log_its_address(files, telegram, log_capture):
    configure_logging("DEBUG")
    logging.getLogger().addHandler(log_capture)
    records = []
    unfiltered = logging.Handler()
    unfiltered.emit = lambda record: records.append(record.getMessage())
    logging.getLogger().addHandler(unfiltered)
    try:
        await files.fetch(FILE_ID)
    finally:
        logging.getLogger().removeHandler(unfiltered)
    assert TOKEN not in "\n".join([*records, log_capture.text])


# --- Reports ----------------------------------------------------------------------------


def outcome(failure=None, **values) -> IngestOutcome:
    defaults = {
        "document_id": 12,
        "responsible_id": 7,
        "title": TITLE,
        "file_format": DocumentFormat.PDF,
        "scope": Scope(DocumentScope.DEPARTMENTS, department_ids=(3,)),
        "failure": failure,
        "can_retry": failure == RejectReason.SYSTEM,
        "replaced_document_id": None,
        "unit_count": None if failure else 12,
    }
    return IngestOutcome(**defaults | values)


def person(**values) -> Principal:
    defaults = {"role": Role.ADMIN, "status": EmployeeStatus.ACTIVE}
    return Principal(7, 700, **defaults | values)


@pytest.fixture
def people(monkeypatch):
    """The employees by ID, instead of the database."""
    found = {7: person()}

    async def read_profile_by_id(session, employee_id):
        return found.get(employee_id)

    async def departments(session):
        return [(3, "Phòng Kinh doanh"), (4, "Kho")]

    fake = SimpleNamespace(read_profile_by_id=read_profile_by_id, departments=departments)
    monkeypatch.setattr(telegram_files, "identity", fake)
    return found


@pytest.fixture
def reporter(bot, people):
    return DocumentReporter(bot, MagicMock(return_value=AsyncMock()))


async def test_ac2_report_names_document_scope_and_pages(reporter, telegram):
    await reporter.send(outcome())
    text = f"Đã dùng được: {TITLE} · Phòng Kinh doanh · 12 trang."
    # The name of a file may look like a link.
    expected = {"chat_id": 700, "text": text, "preview": NO_PREVIEW, "buttons": []}
    assert telegram.messages == [expected]


@pytest.mark.parametrize(
    ("preferred", "code", "lang"),
    [
        (None, None, Lang.VI),
        (None, "id", Lang.ID),
        (None, "en-US", Lang.EN),
        (None, "fr", Lang.VI),
        (Lang.EN, "id", Lang.EN),
    ],
)
async def test_ac22_report_is_in_the_display_language(
    reporter, people, telegram, preferred, code, lang
):
    people[7] = person(preferred_language=preferred, telegram_language_code=code)
    await reporter.send(outcome(RejectReason.SYSTEM))
    [message] = telegram.messages
    reason = t("documents.retry", lang)
    assert message["text"] == t("documents.failed", lang, title=TITLE, reason=reason)
    assert message["buttons"] == [(t("documents.btn_retry", lang), "docs:retry:12")]


@pytest.mark.parametrize("reason", RejectReason)
async def test_ac3_only_a_failure_of_the_system_can_be_retried(reporter, telegram, reason):
    await reporter.send(outcome(reason, page_units=30, free_page_units=20))
    [message] = telegram.messages
    assert bool(message["buttons"]) == (reason == RejectReason.SYSTEM)


async def test_failure_after_the_time_for_a_retry_has_no_button(reporter, telegram):
    await reporter.send(outcome(RejectReason.SYSTEM, can_retry=False))
    [message] = telegram.messages
    assert message["buttons"] == []
    assert "Thử lại" not in message["text"]


async def test_somebody_who_is_no_longer_administrator_is_told(reporter, people, telegram):
    people[7] = person(role=Role.EMPLOYEE)
    await reporter.send(outcome(RejectReason.ADMIN_REVOKED))
    [message] = telegram.messages
    assert "không còn là quản trị viên" in message["text"]


@pytest.mark.parametrize("status", [EmployeeStatus.BLOCKED, EmployeeStatus.PENDING, None])
async def test_account_without_access_gets_no_report(reporter, people, telegram, status):
    people[7] = person(status=status) if status else None
    await reporter.send(outcome(RejectReason.ADMIN_REVOKED))
    assert telegram.calls == []


@pytest.mark.parametrize("failing", ["telegram", "database"])
async def test_ac20_failed_report_is_only_logged(
    reporter, people, telegram, failing, monkeypatch, log_capture
):
    if failing == "telegram":
        telegram.failures["sendMessage"] = refusal(403, f"Forbidden: {FILE_URL} {TITLE}")
    else:
        broken = AsyncMock(side_effect=RuntimeError(TITLE))
        monkeypatch.setattr(telegram_files.identity, "read_profile_by_id", broken)
    await reporter.send(outcome())
    [record] = [r for r in log_capture.records if r["event"] == "documents.report_failed"]
    assert record["document_id"] == 12
    assert record["error_type"] == ("Forbidden" if failing == "telegram" else "RuntimeError")
    assert TITLE not in log_capture.text
    assert TOKEN not in log_capture.text


async def test_cancelled_report_is_logged(reporter, monkeypatch, log_capture):
    monkeypatch.setattr(telegram_files, "send_text", lambda *args, **options: asyncio.sleep(60))
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(reporter.send(outcome()), 0.05)
    [record] = [r for r in log_capture.records if r["event"] == "documents.report_failed"]
    assert (record["document_id"], record["reason"]) == (12, "cancelled")


async def test_report_does_not_wait_forever(reporter, monkeypatch, log_capture):
    monkeypatch.setattr(telegram_files, "REPORT_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(telegram_files, "send_text", lambda *args, **options: asyncio.sleep(60))
    async with asyncio.timeout(5):
        await reporter.send(outcome())
    assert "documents.report_failed" in log_capture.text
