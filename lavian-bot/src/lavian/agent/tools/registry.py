"""Tools that the model may call, filtered by the permissions of the employee (ADR-005)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from lavian.agent.tools.reply_language import SET_REPLY_LANGUAGE
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import Permission, Principal
from lavian.llm.types import ToolSchema


@dataclass(frozen=True, slots=True)
class ToolSpec[Args: BaseModel]:
    """A tool. The handler acts for the principal it is given, never for one named in ``args``."""

    name: str
    description: str
    args_schema: type[Args]
    permission: Permission
    handler: Callable[[Principal, Args], Awaitable[str]]

    def schema(self) -> ToolSchema:
        """Return the description of the tool that is sent to the model."""
        return ToolSchema(self.name, self.description, self.args_schema.model_json_schema())


class ToolRegistry:
    """The available tools; empty until a module registers one."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec[Any]] = {}

    def register(self, spec: ToolSpec[Any]) -> None:
        if spec.name in self._tools or spec.name == SET_REPLY_LANGUAGE:
            raise ValueError(f"tool {spec.name!r} is already registered")
        self._tools[spec.name] = spec

    def tools_for(self, principal: Principal) -> list[ToolSpec[Any]]:
        """Return the tools the principal may use, in registration order."""
        return [
            spec
            for spec in self._tools.values()
            if PermissionPolicy.allows(principal, spec.permission)
        ]

    def find_for(self, principal: Principal, name: str) -> ToolSpec[Any] | None:
        """Return the tool, or None when it does not exist or the principal may not use it."""
        spec = self._tools.get(name)
        if spec is None or not PermissionPolicy.allows(principal, spec.permission):
            return None
        return spec
