"""Administrative document flows through Telegram, Redis and PostgreSQL."""

import pytest
from sqlalchemy import func, select

from lavian.db.models import Document, DocumentPassage
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.knowledge.types import DocumentScope
from tests.acceptance.harness import new_marker
from tests.knowledge.files import pdf_file

pytestmark = pytest.mark.db


@pytest.mark.parametrize("lang", Lang)
async def test_ac1_ac2_ac22_confirm_before_processing_and_report(library, lang):
    bot = library
    admin = await bot.principal(bot.admin)
    await bot.identity.set_preferred_language(admin, lang)
    title, body = new_marker(), new_marker()
    bot.markers.append(body)
    message = await bot.send_file(bot.admin, title + ".pdf", pdf_file("Company policy " + body))
    assert message.text == t("documents.scope", lang, title=title)
    await bot.click("doc:scope:", suffix=":company")
    assert message.text == t(
        "documents.confirm", lang, title=title, scope=t("documents.scope_company", lang)
    )
    assert not bot.files.downloads and not bot.ingestion_queue.calls
    assert await bot.container.documents.list_all(admin, offset=0, limit=10) == ([], 0)
    await bot.click("doc:ok:")
    assert message.text == t("documents.processing", lang)
    assert len(bot.ingestion_queue.calls) == 1 and not bot.files.downloads
    outcome = await bot.process_file()
    assert outcome and not outcome.failure and outcome.unit_count == 1
    details = " · ".join(
        (title, t("documents.scope_company", lang), t("documents.page", lang, count=1))
    )
    assert bot.last_message(bot.admin).text == t("documents.ready", lang, details=details)
    assert len(bot.files.downloads) == 1


async def test_ac3_ac4_wrong_extension_corrupt_file_and_ordinary_employee(library):
    bot = library
    user = await bot.active_employee()
    message = await bot.send_file(user, new_marker() + ".txt", b"sample")
    assert message.text == t("unsupported", Lang.VI)
    message = await bot.send_file(bot.admin, new_marker() + ".zip", b"sample")
    assert message.text == t("documents.reason.wrong_format", Lang.VI)
    assert not bot.files.downloads and not bot.ingestion_queue.calls
    assert not await bot.container.document_access.visible((await bot.principal(user)).employee_id)
    title = new_marker()
    await bot.send_file(bot.admin, title + ".pdf", b"%PDF-1.7\ninvalid")
    await bot.choose_scope("company")
    result = await bot.process_file()
    assert result and result.failure
    assert t(f"documents.reason.{result.failure}", Lang.VI) in bot.last_message(bot.admin).text
    assert await bot.say(user, "/docs") == [t("documents.empty", Lang.VI)]


async def test_ac5_ac6_ac16_ac20_manage_scope_replace_and_delete(library, log_capture):
    bot = library
    user = await bot.active_employee(department="Sales")
    other = await bot.active_employee(department="Support")
    title = new_marker()
    old = await bot.publish(title, "Allowance " + new_marker())
    admin = await bot.principal(bot.admin)
    [page] = await bot.say(bot.admin, "/docs")
    assert title in page and f"#{old}" in page
    await bot.click(f"docs:open:{old}")
    await bot.click(f"docs:scope:{old}")
    await bot.choose_scope("departments", "Sales")
    changed = await bot.container.documents.get(admin, old)
    assert changed.scope.kind == DocumentScope.DEPARTMENTS
    assert await bot.say(user, "/docs") == [title]
    assert await bot.say(other, "/docs") == [t("documents.empty", Lang.VI)]
    replacement = await bot.queue_file(title, "New allowance " + new_marker(), replace_id=old)
    assert await bot.say(user, "/docs") == [title]
    assert await bot.say(other, "/docs") == [t("documents.empty", Lang.VI)]
    result = await bot.process_file()
    assert result and result.replaced_document_id == old and not result.failure
    assert await bot.container.documents.get(admin, old) is None
    assert await bot.say(other, "/docs") == [title]
    await bot.remove_document(replacement)
    assert await bot.say(user, "/docs") == [t("documents.empty", Lang.VI)]
    for event, number in [
        ("uploaded", old),
        ("scope_changed", old),
        ("uploaded", replacement),
        ("deleted", replacement),
    ]:
        record = next(
            row
            for row in log_capture.records
            if row["event"] == f"documents.{event}" and row.get("document_id") == number
        )
        assert record["actor_employee_id"] == admin.employee_id
        if number == replacement and event == "uploaded":
            assert record["replaced_document_id"] == old


async def test_ac17_pending_replacement_cannot_bring_deleted_text_back(library):
    bot = library
    user = await bot.active_employee()
    title, secret = new_marker(), new_marker()
    old = await bot.publish(title, "Allowance " + secret)
    query = "Allowance " + new_marker()
    bot.search_reply(query, f"Thông tin trợ cấp là {secret}. [S1]")
    [answer] = await bot.say(user, "Trợ cấp của công ty là gì?")
    assert secret in answer and title in answer
    pending = new_marker()
    await bot.queue_file(title, "Replacement " + pending, replace_id=old)
    await bot.remove_document(old)
    assert t("documents.also_deleted", Lang.VI) in bot.last_message(bot.admin).text
    assert await bot.process_file() is None
    assert len(bot.files.downloads) == 1
    bot.llm.add("Xin chào bạn. [GENERAL]")
    await bot.say(user, "Chào bạn")
    async with bot.container.engine.connect() as connection:
        for table in (Document, DocumentPassage):
            assert await connection.scalar(select(func.count()).select_from(table)) == 0
    stored = await bot.redis_keys.content()
    for marker in (title, secret, pending):
        assert marker not in stored
        assert marker not in str(bot.conversation())
