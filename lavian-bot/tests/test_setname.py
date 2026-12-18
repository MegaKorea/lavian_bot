import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema
from telegram import Chat, Message, MessageEntity, Update, User
from telegram.ext import Application, ExtBot

from lavian.bot.admin_parser import parse_setname
from lavian.bot.app import ProfileCommands, register_profiles
from lavian.db.engine import create_session_factory
from lavian.db.models import Department, Employee, EmployeeStatus, Role
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import Lang
from lavian.identity.service import IdentityService, clean_text
from lavian.identity.types import PermissionDenied

ADMIN = User(11, "Admin", False)
STAFF = User(22, "Staff", False)


@pytest.mark.parametrize(
    "args", ["", "12", "12; ", "abc; X", "0; X", "-1; X", "2; X; Y", "٢; X", f"{2**63}; X"]
)
def test_invalid_syntax(args):
    with pytest.raises(ValueError):
        parse_setname(args)


@pytest.mark.parametrize(
    ("lang", "greeting"),
    [(Lang.VI, "Chào anh/chị!"), (Lang.EN, "Hello!"), (Lang.ID, "Selamat datang!")],
)
def test_ac29_welcome_text_without_name(lang, greeting):
    assert welcome_text(None, lang) == welcome_text("", lang) == greeting
    assert "/setname <tg_id>;" in t("admin.setname.usage", lang)
    assert "Tên" in welcome_text("Tên", lang)


def test_clean_name():
    assert clean_text("  Nguye\u0302\u0303n  \n\t\u200bVăn\x00  An ") == "Nguyễn Văn An"


@pytest.fixture
async def commands(settings, fake_redis):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to a PostgreSQL asyncpg test database")
    schema = "test_name_" + uuid4().hex
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        async with engine.begin() as conn:
            await conn.execute(CreateSchema(schema))
            await conn.run_sync(Department.__table__.create)
            await conn.run_sync(Employee.__table__.create)
        sessions = create_session_factory(engine)
        service = IdentityService(sessions, fake_redis)
        await service.bootstrap_admins([11])
        async with sessions.begin() as session:
            session.add_all(
                [
                    Employee(
                        telegram_user_id=uid,
                        full_name="Old",
                        status=status,
                        welcomed_at=datetime.now(UTC),
                    )
                    for uid, status in [(22, EmployeeStatus.ACTIVE), (33, EmployeeStatus.BLOCKED)]
                ]
            )
        yield ProfileCommands(service)
    finally:
        async with engine.begin() as conn:
            await conn.execute(DropSchema(schema, if_exists=True, cascade=True))
        await engine.dispose()


@pytest.mark.db
async def test_ac29_setname_reflected_in_whois(commands, fake_redis, log_capture):
    reply = commands.reply
    assert await reply(ADMIN, "start", "") == "Chào anh/chị!"
    assert "Họ tên: —" in await reply(ADMIN, "whois", "11")
    for uid in (11, 22, 33):
        before = await commands.identity.get_principal(uid)
        key = f"idn:{uid}"
        assert 0 < await fake_redis.pttl(key) <= 60000
        result = await reply(ADMIN, "setname", f"{uid};  Secret\n   Name{uid}")
        assert result == f"Đã cập nhật họ tên của {uid}: Secret Name{uid}"
        assert not await fake_redis.exists(key)
        assert f"Secret Name{uid}" in await reply(ADMIN, "whois", str(uid))
        after = await commands.identity.get_principal(uid)
        assert (after.status, after.role, after.welcomed) == (
            before.status,
            before.role,
            before.welcomed,
        )
    assert await reply(ADMIN, "start", "") == "Chào anh/chị Secret Name11!"
    assert await reply(STAFF, "start", "") == "Chào anh/chị Secret Name22!"
    assert "Secret" not in log_capture.text
    assert log_capture.text.count("admin.set_full_name") == 3


@pytest.mark.db
async def test_ac29_setname_invalid_input_shows_usage(commands):
    reply = commands.reply
    for args in ["22", "22;  ", "22;\u200b", "22; A; B", "abc; A", "22;" + "a" * 129]:
        assert await reply(ADMIN, "setname", args) == t("admin.setname.usage", Lang.VI)
    assert "Old" in await reply(ADMIN, "whois", "22")
    assert "a" * 128 in await reply(ADMIN, "setname", "22;" + "a" * 128)
    assert await reply(ADMIN, "setname", "44; X") == t("admin.error.not_found", Lang.VI)
    await reply(User(44, "Pending", False), "start", "")
    assert await reply(ADMIN, "setname", "44; X") == t("admin.error.status_pending", Lang.VI)
    assert (await commands.identity.get_principal(44)).full_name is None


@pytest.mark.db
async def test_ac29_non_admin_cannot_setname(commands):
    reply = commands.reply
    assert "/setname" not in await reply(STAFF, "help", "")
    assert "/setname" in await reply(ADMIN, "help", "")
    assert await reply(STAFF, "setname", "22; Evil") == await reply(STAFF, "unknown", "")
    service = commands.identity
    staff = await service.get_principal(22)
    with pytest.raises(PermissionDenied):
        await service.set_full_name(staff, 22, "Evil")
    admin = await service.get_principal(11)
    async with service.sessions.begin() as session:
        await session.execute(
            update(Employee).where(Employee.id == admin.employee_id).values(role=Role.EMPLOYEE)
        )
    with pytest.raises(PermissionDenied):
        await service.set_full_name(admin, 22, "Evil")
    async with service.sessions() as session:
        assert (
            await session.scalar(select(Employee.full_name).where(Employee.telegram_user_id == 22))
            == "Old"
        )


@pytest.mark.db
async def test_telegram_setname(commands, monkeypatch):
    send = AsyncMock()
    monkeypatch.setattr(ExtBot, "send_message", send)
    monkeypatch.setattr(ExtBot, "initialize", AsyncMock())
    app = Application.builder().token("123:test").build()
    register_profiles(app, commands.identity)
    async with app:
        for kind in ("group", "private"):
            msg = Message(
                1,
                datetime.now(UTC),
                Chat(11, kind),
                from_user=ADMIN,
                text="/setname 22; Nguyễn An",
                entities=[MessageEntity("bot_command", 0, 8)],
            )
            msg.set_bot(app.bot)
            await app.process_update(Update(1, message=msg))
    send.assert_awaited_once()
    assert send.await_args.kwargs["text"] == "Đã cập nhật họ tên của 22: Nguyễn An"


@pytest.mark.db
async def test_ac29_concurrent_read_cannot_restore_old_name(commands, monkeypatch, fake_redis):
    service = commands.identity
    actor = await service.get_principal(11)
    original = service._read

    async def read_then_rename(uid):
        old = await original(uid)
        await service.set_full_name(actor, uid, "New")
        return old

    with monkeypatch.context() as patch:
        patch.setattr(service, "_read", read_then_rename)
        assert (await service.get_principal(22)).full_name == "Old"
    assert not await fake_redis.exists("idn:22")
    assert (await service.get_principal(22)).full_name == "New"
