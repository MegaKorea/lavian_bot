from lavian.identity.types import Role


def telegram_id(value: str) -> int:
    value = value.strip()
    if not (value.isascii() and value.isdecimal() and 0 < int(value) < 2**63):
        raise ValueError("invalid Telegram ID")
    return int(value)


def parse_profile_field(args: str) -> tuple[int, str]:
    uid, name = args.split(";")
    if not name.strip():
        raise ValueError("missing profile field")
    return telegram_id(uid), name.strip()


parse_setname = parse_profile_field


def parse_approval(args: str) -> tuple[int, str, str, Role]:
    uid, name, department, role = (part.strip() for part in args.split(";"))
    if not name or not department:
        raise ValueError("missing profile fields")
    return telegram_id(uid), name, department, Role(role)


def parse_role(args: str) -> tuple[int, Role]:
    uid, role = args.split()
    return telegram_id(uid), Role(role)
