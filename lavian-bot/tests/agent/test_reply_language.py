"""The tool with which the model keeps a reply language (AC-19, ADR-008)."""

import json

import pytest

from lavian.agent.tools.reply_language import (
    SET_REPLY_LANGUAGE,
    read_language,
    reply_language_tool,
)
from lavian.i18n.types import Lang


def test_ac19_tool_offers_exactly_the_supported_languages():
    tool = reply_language_tool()
    assert (tool.name, bool(tool.description)) == (SET_REPLY_LANGUAGE, True)
    assert list(tool.parameters["properties"]) == tool.parameters["required"] == ["language"]
    assert tool.parameters["properties"]["language"]["enum"] == list(Lang)


def test_tool_schema_has_no_references():
    """Some providers do not resolve them."""
    schema = json.dumps(reply_language_tool().parameters)
    assert "$ref" not in schema and "$defs" not in schema


@pytest.mark.parametrize("lang", list(Lang))
def test_ac19_every_supported_language_is_read(lang):
    assert read_language(json.dumps({"language": lang})) is lang


@pytest.mark.parametrize(
    "arguments",
    [
        "",
        "{",
        "null",
        "[]",
        '"en"',
        "{}",
        '{"language": "fr"}',
        '{"language": "EN"}',
        '{"language": null}',
        '{"language": ["en"]}',
        '{"lang": "en"}',
        '{"language": "\ud800"}',
        "[" * 100_000,
    ],
    ids=lambda text: ascii(text[:22]),
)
def test_invalid_arguments_name_no_language(arguments):
    assert read_language(arguments) is None
