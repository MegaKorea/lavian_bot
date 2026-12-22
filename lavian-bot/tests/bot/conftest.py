from unittest.mock import AsyncMock

import pytest
from telegram import Update
from telegram.ext import TypeHandler

from lavian.identity.service import IdentityService
from tests.bot.fakes import ACTIVE, PENDING, TelegramHarness


@pytest.fixture
async def adapter(settings, fake_redis):
    identity = AsyncMock(spec=IdentityService)
    identity.get_principal.return_value = ACTIVE
    identity.register_pending.return_value = PENDING, False
    harness = TelegramHarness(settings, fake_redis, identity)
    async with harness.app:
        yield harness
    await harness.container.close()


@pytest.fixture
def downstream(adapter):
    """Handler behind the gates: it runs only for updates that the gates let through."""
    handler = AsyncMock()
    adapter.app.add_handler(TypeHandler(Update, handler), group=2)
    return handler
