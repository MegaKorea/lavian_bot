import pytest

from lavian.bot.admin_parser import (
    parse_approval,
    parse_role,
    parse_setdept,
    parse_setname,
    telegram_id,
)
from lavian.identity.types import Role

BAD_IDS = ["", "abc", "0", "-1", "+1", "1.5", "2 3", "٢", str(2**63), "9" * 5000]


@pytest.mark.parametrize("value", BAD_IDS)
def test_telegram_id_rejects_anything_but_a_positive_bigint(value):
    with pytest.raises(ValueError):
        telegram_id(value)


def test_telegram_id_accepts_surrounding_spaces_and_the_largest_id():
    assert telegram_id(" 22\n") == 22
    assert telegram_id(str(2**63 - 1)) == 2**63 - 1


@pytest.mark.parametrize("role", Role)
def test_valid_approval_is_cleaned(role):
    args = f" 22 ;  Nguyễn \u200b  An ; Kinh\n doanh ; {role.value} "
    assert parse_approval(args) == (22, "Nguyễn An", "Kinh doanh", role)


@pytest.mark.parametrize(
    "args",
    [
        "",
        "22",
        "22; An; IT",
        "22; An; IT; employee; x",
        "22; An; IT; employee;",
        "abc; An; IT; employee",
        "22; ; IT; employee",
        "22; \u200b; IT; employee",
        "22; An; ; employee",
        "22; An; IT; ",
        "22; An; IT; boss",
        "22; An; IT; Admin",
        "22; " + "x" * 129 + "; IT; employee",
        "22; An; " + "x" * 101 + "; employee",
    ],
)
def test_invalid_approval(args):
    with pytest.raises(ValueError):
        parse_approval(args)


@pytest.mark.parametrize(("parse", "limit"), [(parse_setname, 128), (parse_setdept, 100)])
def test_profile_field_length_is_measured_after_cleaning(parse, limit):
    assert parse(f"22;  {'x' * (limit - 2)}   y \u200b") == (22, "x" * (limit - 2) + " y")
    for value in ("x" * (limit + 1), "", " \n", "\u200b", "A; B"):
        with pytest.raises(ValueError):
            parse(f"22; {value}")
    with pytest.raises(ValueError):
        parse("22")


def test_role_arguments():
    assert parse_role("22   manager") == (22, Role.MANAGER)
    for args in ("", "22", "manager 22", "22 owner", "22 ADMIN", "22 admin x", "22; admin"):
        with pytest.raises(ValueError):
            parse_role(args)
