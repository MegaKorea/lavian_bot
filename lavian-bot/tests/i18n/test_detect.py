"""The heuristic for the language of a text (AC-24, ADR-008)."""

import time
import unicodedata
from itertools import combinations

import pytest

from lavian.i18n.detect import FUNCTION_WORDS, guess_language
from lavian.i18n.types import Lang

VI, EN, ID = Lang.VI, Lang.EN, Lang.ID

HOSTILE = [
    "",
    "   \n\t",
    "\x00",
    "👍👩‍👩‍👧",
    "answer in " * 50_000,
    "a" * 1_000_000,
    "in " + "english " * 100_000,
    "please " * 100_000,
    "'a " * 100_000,
    "“" * 300_000,
    " " * 1_000_000,
]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        *(
            (text, VI)
            for text in [
                "Lãi kép là gì?",
                "Cho mình hỏi về hợp đồng này với",
                "ko dc",
                "mình ko hiểu, giải thích lại nhé",
                "Tôi cần báo cáo của tháng này",
                "Nếu khách hàng không trả lời thì sao?",
                "Anh phụ trách những khách hàng nào?",
                "TÔI KHÔNG ĐƯỢC DUYỆT",
                "Giải thích lãi kép",
                "file này đc chưa",
                "Có thể gửi cho tôi một bản không ạ",
            ]
        ),
        *(
            (text, EN)
            for text in [
                "What is compound interest?",
                "idk",
                "pls explain this",
                "How do I submit the report?",
                "I’m not sure",  # noqa: RUF001
                "Can you help me with my contract?",
                "btw the file is wrong",
                "Please send it to the manager",
                "We have a meeting on Monday",
                "ｔｈｅ report is late",  # noqa: RUF001
                "Your request will be processed",
            ]
        ),
        *(
            (text, ID)
            for text in [
                "sy blm ngerti… bs jelasin gk?",
                "Apa itu bunga majemuk?",
                "Tolong kirim laporan ini",
                "gimana cara pakai aplikasi yg baru",
                "Saya tidak bisa membuka file",
                "gue gak paham",
                "Anda dapat menghubungi admin",
                "Laporan untuk bulan ini sudah selesai",
                "udah dikirim ke klien",
                "Karena libur, kantor tutup",
                "krn hujan sy telat bgt",
            ]
        ),
        *((text, None) for text in ["ok", "👍", "100tr", "", "...", "2026", "Budi Santoso"]),
    ],
)
def test_guess_language_table(text: str, expected: Lang | None) -> None:
    assert guess_language(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Anda menangani pelanggan di wilayah miền Nam.", ID),
        ("You handle customers in the miền Nam region.", EN),
        ("Mr. Nguyễn Văn Đức is the contact for Cần Thơ.", EN),
        ("Anh phụ trách khách hàng khu vực Jawa Timur.", VI),
    ],
)
def test_guess_language_formal_replies_with_vietnamese_names(text: str, expected: Lang) -> None:
    assert guess_language(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("I'm sorry, but I can't help with that request.", EN),
        ("Compound interest means interest earned on previous interest.", EN),
        ("Bunga majemuk berarti bunga dihitung atas pokok serta bunga sebelumnya.", ID),
        ("Lãi kép là lãi được tính trên cả gốc và lãi trước đó.", VI),
    ],
)
def test_guess_language_common_formal_replies(text: str, expected: Lang) -> None:
    assert guess_language(text) is expected


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        # The best score must reach 0.1.
        ({"the": 1, "x": 9}, EN),
        ({"the": 1, "x": 10}, None),
        # The best score must reach 1.5 times the second one.
        ({"the": 3, "yang": 2}, EN),
        ({"the": 7, "yang": 5}, None),
        ({"the": 5, "yang": 5}, None),
        ({"anh": 5, "yang": 5}, None),
        # Half of the tokens carry Vietnamese marks and the others score under 0.15.
        ({"lãi": 50, "x": 50}, VI),
        ({"lãi": 49, "x": 51}, None),
        ({"lãi": 50, "the": 14, "x": 36}, VI),
        ({"lãi": 50, "the": 15, "x": 35}, EN),
        ({"lãi": 50, "yang": 15, "x": 35}, ID),
        ({"đi": 1, "x": 1}, VI),
    ],
)
def test_guess_language_thresholds_are_exact(counts: dict[str, int], expected: Lang | None) -> None:
    text = " ".join(word for word, count in counts.items() for _ in range(count))
    assert guess_language(text) is expected


@pytest.mark.parametrize(
    "text", ["Giải thích lãi kép", "ĐƯỢC KHÔNG Ạ", "Mr. Nguyễn Văn Đức is the contact"]
)
def test_guess_language_ignores_unicode_form(text: str) -> None:
    expected = guess_language(text)
    assert expected is not None
    assert guess_language(unicodedata.normalize("NFD", text)) is expected
    assert guess_language("\u200b".join(text)) is expected
    assert guess_language(text.upper()) is expected


def test_function_words_are_clean_and_unambiguous() -> None:
    for words in FUNCTION_WORDS.values():
        assert all(word.isalpha() and word == word.casefold() for word in words)
        assert all(word == unicodedata.normalize("NFKC", word) for word in words)
    for first, second in combinations(FUNCTION_WORDS.values(), 2):
        assert first & second == set()


@pytest.mark.parametrize("text", HOSTILE, ids=lambda text: f"{text[:8]!a}-{len(text)}")
def test_hostile_input_is_handled_quickly(text: str) -> None:
    started = time.perf_counter()
    guess = guess_language(text)
    assert time.perf_counter() - started < 5
    assert guess is None or guess in Lang
