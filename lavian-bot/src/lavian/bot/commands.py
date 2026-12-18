from dataclasses import dataclass

from lavian.identity.types import Principal, Role


@dataclass(frozen=True)
class CommandInfo:
    name: str
    description_key: str
    min_role: Role


class CommandRegistry:
    def __init__(self) -> None:
        self.commands: dict[str, CommandInfo] = {}

    def add(self, name: str, description_key: str, min_role: Role) -> None:
        self.commands[name] = CommandInfo(name, description_key, min_role)

    def knows(self, name: str) -> bool:
        return name in self.commands

    def visible_for(self, principal: Principal) -> list[CommandInfo]:
        return [
            info
            for info in self.commands.values()
            if info.min_role == Role.EMPLOYEE or principal.role == Role.ADMIN
        ]
