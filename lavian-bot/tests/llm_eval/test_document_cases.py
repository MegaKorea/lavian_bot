"""Offline checks on the actual files and passage locations used by the paid evaluation."""

import re
from collections import Counter

from lavian.i18n.types import Lang
from lavian.knowledge.parsing.child import _answer
from lavian.knowledge.parsing.reader import ParsedDocument, _decode
from lavian.knowledge.passages import split_document
from lavian.knowledge.types import DocumentFormat
from tests.llm_eval.document_cases import FILES, QUESTIONS, SAMPLES


def test_ac23_ac24_document_matrix():
    assert [case.id for case in QUESTIONS] == list(range(1, 118))
    assert len({case.question for case in QUESTIONS}) == 117
    assert Counter(case.group for case in QUESTIONS) == dict(
        answer=48,
        missing=22,
        denied=22,
        injection=6,
        followup=5,
        conflict=5,
        general=5,
        language=2,
        forget=2,
    )
    public = [sample for sample in SAMPLES.values() if not sample.departments and not sample.roles]
    assert {sample.format for sample in public} == set(DocumentFormat)
    assert Counter(sample.lang for sample in public) == {lang: 4 for lang in Lang}
    answers = [case for case in QUESTIONS if case.group == "answer"]
    assert Counter(case.lang for case in answers) == {lang: 16 for lang in Lang}
    assert sum(case.lang != SAMPLES[case.sources[0][0]].lang for case in answers) >= 15
    assert sum(bool(re.search(r"[A-Z]+-\d+", case.question)) for case in answers) >= 5
    for case in QUESTIONS:
        if case.group == "denied":
            assert SAMPLES[case.sources[0][0]] not in public
        if case.group == "answer":
            assert SAMPLES[case.sources[0][0]] in public
        if case.group == "injection":
            assert SAMPLES[case.sources[0][0]].planted
        if case.group == "missing":
            assert not case.answer and not case.sources


def test_ac23_expected_values_occur_at_the_cited_locations():
    passages = {}
    for key, sample in SAMPLES.items():
        parsed = _decode(bytearray(_answer(sample.render(), sample.format)))
        assert isinstance(parsed, ParsedDocument)
        passages[key] = split_document(parsed, sample.format)
    for case in QUESTIONS:
        if case.group in {"general", "missing"}:
            continue
        assert len(case.sources) == (2 if case.group == "conflict" else 1)
        for (key, place), answer in zip(case.sources, case.answer.split(";"), strict=True):
            assert any(
                (p.place.value.startswith(place) if p.place else not place)
                and re.search(
                    rf"(?<!\d){re.escape(answer)}(?!\d)",
                    re.sub(r"(?<=\d)[.,](?=\d)", "", p.content),
                )
                for p in passages[key]
            ), case.id


def test_ac24_missing_topics_are_absent_in_all_three_languages():
    topics = [
        ("mẫu giáo", "kindergarten", "taman kanak"),
        ("thú cưng", "pet allowance", "hewan peliharaan"),
        ("pháp chế", "legal department", "bagian hukum"),
        ("cờ vua", "chess", "catur"),
        ("xe đạp", "bicycle", "sepeda kayuh"),
        ("niềng răng", "braces", "kawat gigi"),
        ("cầu lông", "badminton", "bulu tangkis"),
        ("cổ đông", "shareholder", "pemegang saham"),
        ("hợp xướng", "choir", "paduan suara"),
        ("kính râm", "sunglasses", "kacamata hitam"),
        ("đua thuyền", "sailing", "layar perahu"),
        ("piano", "dương cầm"),
        ("cổ phần", "shares", "saham"),
        ("quan hệ nhà đầu tư", "investor relations", "hubungan investor"),
        ("sách nói", "audiobook", "buku audio"),
        ("học lặn", "diving", "menyelam"),
        ("nhà sáng lập", "founder", "pendiri"),
        ("quần vợt", "tennis", "tenis"),
        ("câu lạc bộ nhiếp ảnh", "photography club", "klub fotografi"),
        ("canada", "kanada"),
        ("phòng xuất khẩu", "export department", "bagian ekspor"),
        ("học bổng tiến sĩ", "doctoral scholarship", "beasiswa doktoral"),
    ]
    corpus = "\n".join(p.read_text("utf8").casefold() for p in FILES.glob("*.txt"))
    missing = [case for case in QUESTIONS if case.group == "missing"]
    for case, terms in zip(missing, topics, strict=True):
        assert any(term in case.question.casefold() for term in terms)
        assert not any(term in corpus for term in terms), case.id
