"""Which tools a principal is offered."""

from dataclasses import replace

import pytest
from pydantic import BaseModel

from lavian.agent.tools.built_in import BUILT_IN_TOOL_NAMES
from lavian.agent.tools.registry import ToolRegistry, ToolSpec
from lavian.agent.tools.search_documents import SEARCH_COMPANY_DOCUMENTS
from lavian.identity.types import EmployeeStatus, Permission, Role
from tests.agent.factories import PRINCIPAL

ADMIN = replace(PRINCIPAL, role=Role.ADMIN)


class Args(BaseModel):
    city: str


async def handler(principal, args) -> str:
    return args.city


def spec(name: str, permission: Permission = Permission.CHAT) -> ToolSpec[Args]:
    return ToolSpec(name, f"About {name}", Args, permission, handler)


@pytest.fixture
def registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(spec("weather"))
    registry.register(spec("staff", Permission.MANAGE_EMPLOYEES))
    return registry


def names(registry, principal) -> list[str]:
    return [tool.name for tool in registry.tools_for(principal)]


def test_registry_is_empty_by_default():
    assert ToolRegistry().tools_for(ADMIN) == []
    assert ToolRegistry().find_for(ADMIN, "weather") is None


def test_tools_filtered_by_permission_in_registration_order(registry):
    assert names(registry, PRINCIPAL) == ["weather"]
    assert names(registry, ADMIN) == ["weather", "staff"]


@pytest.mark.parametrize(
    "change",
    [{"status": EmployeeStatus.BLOCKED}, {"status": EmployeeStatus.PENDING}, {"employee_id": None}],
    ids=["blocked", "pending", "unknown"],
)
def test_no_tools_for_someone_who_is_not_an_active_employee(registry, change):
    principal = replace(ADMIN, **change)
    assert names(registry, principal) == []
    assert registry.find_for(principal, "weather") is None


def test_find_for_checks_the_permission(registry):
    assert registry.find_for(PRINCIPAL, "staff") is None
    found = registry.find_for(ADMIN, "staff")
    assert found is not None
    assert found.name == "staff"


def test_duplicate_name_rejected(registry):
    with pytest.raises(ValueError, match="weather"):
        registry.register(spec("weather", Permission.MANAGE_EMPLOYEES))
    assert names(registry, PRINCIPAL) == ["weather"]


@pytest.mark.parametrize("name", BUILT_IN_TOOL_NAMES)
def test_name_of_a_built_in_tool_rejected(registry, name):
    """The model would be offered two tools with one name, which providers refuse."""
    with pytest.raises(ValueError, match=name):
        registry.register(spec(name))
    assert names(registry, PRINCIPAL) == ["weather"]


def test_name_of_the_document_search_rejected(registry):
    """Also when documents are turned off: they may be turned on later."""
    with pytest.raises(ValueError, match=SEARCH_COMPANY_DOCUMENTS):
        registry.register(spec(SEARCH_COMPANY_DOCUMENTS))


def test_schema_describes_the_arguments():
    schema = spec("weather").schema()
    assert (schema.name, schema.description) == ("weather", "About weather")
    assert schema.parameters["required"] == ["city"]
