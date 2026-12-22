"""Strict parsers for the arguments of the admin commands. Wrong syntax raises ``ValueError``."""

from lavian.identity.types import DEPARTMENT_LIMIT, NAME_LIMIT, Role, clean_text


def telegram_id(value: str) -> int:
    value = value.strip()
    if not (value.isascii() and value.isdecimal() and 0 < int(value) < 2**63):
        raise ValueError("invalid Telegram ID")
    return int(value)


def _field(value: str, limit: int) -> str:
    """Return the cleaned value, measured the same way as in `IdentityService`."""
    text = clean_text(value)
    if not 1 <= len(text) <= limit:
        raise ValueError("invalid profile field")
    return text


def parse_setname(args: str) -> tuple[int, str]:
    uid, name = args.split(";")
    return telegram_id(uid), _field(name, NAME_LIMIT)


def parse_setdept(args: str) -> tuple[int, str]:
    uid, department = args.split(";")
    return telegram_id(uid), _field(department, DEPARTMENT_LIMIT)


def parse_approval(args: str) -> tuple[int, str, str, Role]:
    uid, name, department, role = args.split(";")
    return (
        telegram_id(uid),
        _field(name, NAME_LIMIT),
        _field(department, DEPARTMENT_LIMIT),
        Role(role.strip()),
    )


def parse_role(args: str) -> tuple[int, Role]:
    uid, role = args.split()
    return telegram_id(uid), Role(role)
