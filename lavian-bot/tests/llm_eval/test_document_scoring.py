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
