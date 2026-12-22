from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, filters

from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import Principal, Role

# From the least to the most privileged, to compare a role with a command's `min_role`.
ROLE_ORDER = (Role.EMPLOYEE, Role.MANAGER, Role.DIRECTOR, Role.ADMIN)

type BotApplication = Application[Any, Any, Any, Any, Any, Any]
type Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Coroutine[Any, Any, None]]


@dataclass(frozen=True)
class CommandInfo:
    name: str
    description_key: str
    min_role: Role | None


class CommandRegistry:
    def __init__(self) -> None:
        self.commands: dict[str, CommandInfo] = {}

    def add(self, name: str, description_key: str, min_role: Role | None = None) -> None:
        if name in self.commands:
            raise ValueError("duplicate command registration")
        self.commands[name] = CommandInfo(name, description_key, min_role)

    def knows(self, name: str) -> bool:
        return name in self.commands

    def visible_for(self, principal: Principal) -> list[CommandInfo]:
        rank = ROLE_ORDER.index(principal.role)
        return [
            info
            for info in self.commands.values()
            if info.min_role is None or ROLE_ORDER.index(info.min_role) <= rank
        ]

    def render(self, principal: Principal, lang: Lang, *, unknown: bool = False) -> str:
        lines = [t("unknown_command" if unknown else "help.header", lang)]
        lines.extend(
            f"/{info.name} — {t(info.description_key, lang)}"
            for info in self.visible_for(principal)
        )
        return "\n".join(lines)


def add_command(
    application: BotApplication,
    registry: CommandRegistry,
    name: str,
    callback: Handler,
    description_key: str,
    min_role: Role | None = None,
) -> None:
    handler = CommandHandler(name, callback, filters=filters.UpdateType.MESSAGE)
    registry.add(name, description_key, min_role)
    application.add_handler(handler)
