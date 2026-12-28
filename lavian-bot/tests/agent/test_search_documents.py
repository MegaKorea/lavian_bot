"""Name, schema and arguments of the search tool (ADR-012)."""

import json

import pytest

from lavian.agent.tools.search_documents import (
    MAX_QUERIES,
    SEARCH_COMPANY_DOCUMENTS,
    read_queries,
    search_documents_tool,
)


def test_tool_offers_at_most_three_queries_in_total():
    tool = search_documents_tool()
    queries = tool.parameters["properties"]["queries"]
    assert tool.name == SEARCH_COMPANY_DOCUMENTS == "search_company_documents"
    assert list(tool.parameters["properties"]) == tool.parameters["required"] == ["queries"]
    assert (queries["type"], queries["items"]["type"]) == ("array", "string")
    assert (queries["minItems"], queries["maxItems"]) == (1, MAX_QUERIES) == (1, 3)
    assert "at most 3 queries in total" in tool.description


def test_tool_schema_has_no_references():
    """Some providers do not resolve them."""
    schema = json.dumps(search_documents_tool().parameters)
    assert "$ref" not in schema and "$defs" not in schema


@pytest.mark.parametrize(
    ("queries", "expected"),
    [
        (["phép năm"], ["phép năm"]),
        (
            [" phép năm\n", "annual leave", "cuti tahunan"],
            ["phép năm", "annual leave", "cuti tahunan"],
        ),
    ],
)
def test_queries_are_read(queries, expected):
    assert read_queries(json.dumps({"queries": queries})) == expected


@pytest.mark.parametrize(
    "arguments",
    [
        "",
        "{",
        "null",
        "[]",
        "{}",
        '["a"]',
        '{"queries": []}',
        '{"queries": ["a", "b", "c", "d"]}',
        '{"queries": "a"}',
        '{"queries": null}',
        '{"queries": ["a", ""]}',
        '{"queries": [" \\n"]}',
        '{"queries": [1]}',
        '{"queries": [["a"]]}',
        '{"query": "a"}',
        '{"queries": ["\ud800"]}',
        '{"queries": ["\\ud800"]}',
        "[" * 100_000,
    ],
    ids=lambda text: ascii(text[:30]),
)
def test_invalid_arguments_give_no_queries(arguments):
    assert read_queries(arguments) is None
