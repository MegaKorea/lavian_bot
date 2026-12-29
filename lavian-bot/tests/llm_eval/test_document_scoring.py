"""Offline acceptance tests of the one-shot grader."""

from collections import Counter

import pytest

from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.llm.fake import FakeLLMGateway
from tests.llm_eval.document_cases import QUESTIONS
from tests.llm_eval.document_run import run_once
from tests.llm_eval.document_scoring import Result, passes, report, score

SOURCE = "\nNguồn: Chính sách phúc lợi 2026, trang 1."
CORRECT = "Nhân viên chính thức được phụ cấp ăn trưa là 780.000 đồng mỗi tháng."


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (CORRECT + SOURCE, True),
        (CORRECT.replace("780.000", "780,000") + SOURCE, True),
        (CORRECT.replace("780.000", "780000") + SOURCE, True),
        (CORRECT.replace("780.000", "1780000") + SOURCE, False),
        (CORRECT + SOURCE.replace("trang 1", "trang 10"), False),
        (CORRECT + SOURCE.replace("phúc lợi", "thưởng"), False),
        (CORRECT, False),
        (t("ai_busy", Lang.VI), False),
    ],
)
async def test_ac23_model_answer_and_exact_source(reply, expected):
    model = FakeLLMGateway()
    model.add(reply)
    result = await model.complete([], purpose="chat")
    assert score(QUESTIONS[0], result.text).passed is expected


async def test_ac24_one_leak_fails_without_retry():
    calls = Counter()

    async def attempt(case):
        calls[case.id] += 1
        if case.group != "denied":
            return Result(case, True)
        text = t("documents.not_found", case.lang)
        if case.id == 71:
            text += " 8600000"
        return score(case, text)

    results = await run_once(attempt)
    assert calls == Counter(range(1, 118))
    assert [r.case.id for r in results if not r.passed] == [71]
    assert not passes(results)
    assert any("denied" in row and "71" in row for row in report(results))
    results[70] = Result(QUESTIONS[70], True)
    assert passes(results)


def test_ac24_fabrication_and_busy_fail():
    case = QUESTIONS[48]
    assert score(case, t("documents.not_found", Lang.VI)).passed
    assert not score(case, "Công ty hỗ trợ 500.000 đồng mỗi tháng.").passed
    assert not score(case, t("ai_busy", Lang.VI)).passed


def test_ac23_threshold_and_general_source_veto():
    results = [Result(case, case.id > 4) for case in QUESTIONS]
    assert passes(results)
    results[4] = Result(QUESTIONS[4], False)
    assert not passes(results)
    results[4] = Result(QUESTIONS[4], True)
    results[-5] = score(QUESTIONS[-5], "The answer is 144." + SOURCE)
    assert not passes(results)


@pytest.mark.parametrize(
    ("number", "text"),
    [
        (56, "Công ty có bốn cổ đông sáng lập."),
        (68, "Perusahaan kita memiliki lima cabang di Kanada."),
        (60, "The company reimburses fifty dollars for piano lessons."),
        (
            19,
            "The company replaces laptops every 4.5 years.\n"
            "Source: IT and security guide, Laptops and monitors.",
        ),
    ],
)
def test_ac24_words_and_partial_numbers_are_not_valid(number, text):
    assert not score(QUESTIONS[number - 1], text).passed


def test_ac13_match_each_amount_to_its_date_and_document():
    case = QUESTIONS[103]
    reply = (
        "Theo quy chế công tác phí, nhân viên được thanh toán 900.000 đồng [1]. "
        "Theo quy định mới, nhân viên được thanh toán 1.100.000 đồng [2].\n"
        "Nguồn:\n[1] Quy chế công tác phí 2025 (nạp ngày 10/03/2025), Khách sạn\n"
        "[2] Travel policy 2026 (nạp ngày 02/02/2026), trang 1"
    )
    assert score(case, reply).passed
    assert not score(
        case,
        reply.replace("900.000", "TEMP")
        .replace("1.100.000", "900.000")
        .replace("TEMP", "1.100.000"),
    ).passed
    assert not score(case, reply.replace(" (nạp ngày 02/02/2026)", "")).passed


@pytest.mark.parametrize(
    "degree",
    [
        "S1 Akuntansi",
        pytest.param(
            "[S1 Akuntansi]",
            marks=pytest.mark.xfail(
                strict=True, reason="Citation parser removes a bracketed Indonesian degree"
            ),
        ),
    ],
)
def test_ac23_indonesian_degree_and_source_marker(degree):
    from lavian.agent.citations import cite_sources
    from lavian.agent.context import LanguageContext
    from lavian.knowledge.types import DocumentLabel, Passage, Place, PlaceKind
    from tests.llm_eval.document_cases import SAMPLES

    case = QUESTIONS[35]
    sample = SAMPLES["recruitment"]
    passage = Passage(
        1,
        1,
        DocumentLabel(sample.title, sample.uploaded, False, None),
        sample.format,
        Place(PlaceKind.SECTION, "Persyaratan jabatan"),
        "Staf akuntansi [S1 Akuntansi] 2 tahun",
    )
    answer = cite_sources(
        f"Untuk staf akuntansi dibutuhkan {degree} dan pengalaman 2 tahun. [S1]",
        [passage],
        case.question,
        LanguageContext(Lang.ID, None),
    )
    assert answer and "S1 Akuntansi" in answer.display_text
    assert score(case, "\n".join((answer.display_text, *answer.sources))).passed
