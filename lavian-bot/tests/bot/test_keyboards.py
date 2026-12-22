import pytest

from lavian.bot.keyboards import MemoryAction, forget_keyboard, memory_keyboard, parse_callback
from lavian.i18n.translate import t
from lavian.i18n.types import Lang

NONCE = "0123456789abcdef" * 2
MAX_BIGINT = 2**63 - 1


def buttons(keyboard):
    return [button for row in keyboard.inline_keyboard for button in row]


@pytest.mark.parametrize("lang", list(Lang))
def test_every_button_is_localized_and_parses_within_the_telegram_limit(lang):
    pages = memory_keyboard([MAX_BIGINT, 5], 11, 2, 3, lang)
    found = buttons(pages) + buttons(forget_keyboard(NONCE, lang))
    assert [(b.text, parse_callback(b.callback_data)) for b in found] == [
        (f"{t('memory.btn_delete', lang)} 11", (MemoryAction.DELETE, str(MAX_BIGINT))),
        (f"{t('memory.btn_delete', lang)} 12", (MemoryAction.DELETE, "5")),
        (t("memory.btn_prev", lang), (MemoryAction.PAGE, "1")),
        (t("memory.btn_next", lang), (MemoryAction.PAGE, "3")),
        (t("memory.btn_delete_all", lang), (MemoryAction.DELETE_ALL, "")),
        (t("forget.btn_yes", lang), (MemoryAction.CONFIRM, NONCE)),
        (t("forget.btn_no", lang), (MemoryAction.CANCEL, NONCE)),
    ]
    assert all(len(b.callback_data.encode()) <= 64 for b in found)


@pytest.mark.parametrize(
    ("page", "pages", "targets"),
    [(1, 1, []), (1, 2, ["mem:page:2"]), (2, 2, ["mem:page:1"])],
)
def test_navigation_only_leads_to_existing_pages(page, pages, targets):
    data = [b.callback_data for b in buttons(memory_keyboard([5], 1, page, pages, Lang.VI))]
    assert [value for value in data if value.startswith("mem:page:")] == targets


@pytest.mark.parametrize(
    "data",
    [
        "",
        "mem",
        "mem:del:",
        "mem:del:0",
        "mem:del:-1",
        "mem:del:1 ",
        "mem:del:1\n",
        "mem:del:1:2",
        "mem:del:٣",
        "mem:del:" + "9" * 20,
        "mem:page:0",
        "mem:page:99999",
        "mem:all:1",
        "MEM:all",
        "fg:yes",
        "fg:yes:",
        "fg:yes:" + NONCE[:-1],
        "fg:yes:" + NONCE.upper(),
        "fg:maybe:" + NONCE,
        "lang:set:vi",
    ],
)
def test_malformed_callback_data_is_not_parsed(data):
    assert parse_callback(data) is None
