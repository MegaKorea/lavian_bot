"""Display language (AC-20; TC-8 to TC-10)."""

import pytest

from lavian.i18n.resolve import normalize_language_code, resolve_display_language
from lavian.i18n.types import Lang


@pytest.mark.parametrize(
    ("preferred", "update_code", "stored_code", "expected"),
    [
        (None, "en-US", None, (Lang.EN, "telegram")),
        (None, "id", None, (Lang.ID, "telegram")),
        (None, "in", None, (Lang.ID, "telegram")),
        (None, "vi", None, (Lang.VI, "telegram")),
        (None, "ms", None, (Lang.VI, "default")),
        (None, "zh-hans", None, (Lang.VI, "default")),
        (None, None, None, (Lang.VI, "default")),
        (Lang.EN, "id", "vi", (Lang.EN, "preferred")),
        (Lang.VI, None, "id", (Lang.VI, "preferred")),
        # An unsupported current code must not fall back to the older stored one.
        (None, "fr", "en", (Lang.VI, "default")),
        (None, "ms", "id", (Lang.VI, "default")),
        (None, None, "en-GB", (Lang.EN, "stored")),
        (None, None, "fr", (Lang.VI, "default")),
        (None, "", "id", (Lang.ID, "stored")),
        (None, "  ", "id", (Lang.ID, "stored")),
        (None, "", None, (Lang.VI, "default")),
    ],
)
def test_ac20_resolve_order_preferred_then_telegram_then_stored_then_vi(
    preferred: Lang | None,
    update_code: str | None,
    stored_code: str | None,
    expected: tuple[Lang, str],
) -> None:
    assert resolve_display_language(preferred, update_code, stored_code) == expected


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (["en-US", "EN", "en_us", " en "], Lang.EN),
        (["id-ID", "in", "in-ID"], Lang.ID),
        (["vi-VN", "VI"], Lang.VI),
        (["ms", "ms-MY", "zh-hans", "zh-Hant-TW", "fr", "iw", "und"], None),
        (["", None, "e", "english", "x" * 10_000, "\x00", "-", "👍"], None),
    ],
)
def test_ac20_normalize_language_code(codes: list[str | None], expected: Lang | None) -> None:
    assert [normalize_language_code(code) for code in codes] == [expected] * len(codes)
