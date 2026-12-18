def telegram_id(value: str) -> int:
    value = value.strip()
    if not (value.isascii() and value.isdecimal() and 0 < int(value) < 2**63):
        raise ValueError("invalid Telegram ID")
    return int(value)


def parse_setname(args: str) -> tuple[int, str]:
    uid, name = args.split(";")
    if not name.strip():
        raise ValueError("missing name")
    return telegram_id(uid), name.strip()
