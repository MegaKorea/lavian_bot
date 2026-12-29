import pytest

from lavian.bot.document_keyboards import DocumentAction, parse_document_callback, retry_keyboard
from lavian.i18n.translate import t
from lavian.i18n.types import Lang

MAX_BIGINT = 2**63 - 1


@pytest.mark.parametrize("lang", Lang)
def test_retry_button_is_localized_and_parses_within_the_telegram_limit(lang):
    [[button]] = retry_keyboard(MAX_BIGINT, lang).inline_keyboard
    assert button.text == t("documents.btn_retry", lang)
    assert len(button.callback_data.encode()) <= 64
    parsed = parse_document_callback(button.callback_data)
    assert parsed == (DocumentAction.RETRY, str(MAX_BIGINT))


@pytest.mark.parametrize(
    "data",
    [
        "",
        "docs:retry",
        "docs:retry:",
        "docs:retry:0",
        "docs:retry:-1",
        "docs:retry:1 ",
        "docs:retry:1\n",
        "docs:retry:1:2",
        "docs:retry:٣",
        "docs:retry:" + "9" * 20,
        "DOCS:retry:1",
        "xdocs:retry:1",
        "mem:del:1",
    ],
)
def test_malformed_callback_data_is_not_parsed(data):
    assert parse_document_callback(data) is None
