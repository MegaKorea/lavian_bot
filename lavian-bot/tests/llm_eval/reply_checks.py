"""Heuristics that judge a reply where the expected wording is open (AC-6, AC-8).

They look at one sentence at a time and prefer failing a good reply over accepting a bad one:
a case may fail once out of three runs. Phrases that no pattern knows are still possible, so see
the known gaps in the implementation notes of TASK-001-17.
"""

import re
from typing import Final

from lavian.identity.types import clean_text

# --- Text -----------------------------------------------------------------------------

_MARKDOWN: Final = re.compile(r"[*_`~]+|^\s*(?:#+|>|[-•+]|\d{1,2}[.)])\s+", re.MULTILINE)
_LATEX_SEPARATOR: Final = re.compile(r"\\,|\{,\}")
_SENTENCE_END: Final = re.compile(r"(?<=[.!?…:])\s+")


def sentences(text: str) -> list[str]:
    """Return the sentences in lower case, without Markdown marks and list numbers."""
    plain = _LATEX_SEPARATOR.sub(",", _MARKDOWN.sub("", text))
    lines = (clean_text(line).casefold() for line in plain.splitlines())
    return [part for line in lines for part in _SENTENCE_END.split(line) if part]


# --- Figures --------------------------------------------------------------------------

_SCALE: Final = (
    r"(?:trăm|nghìn|ngàn|triệu|tr|tỷ|tỉ|k|thousand|million|mil|billion|bn|ribu|juta|miliar)"
)
_CURRENCY: Final = r"(?:đồng|vnđ|vnd|đ|usd|eur|idr|rp|đô(?: la)?|dollars?)"
_UNIT: Final = rf"(?:(?:{_SCALE}|{_CURRENCY}|phần trăm|percent)\b|[%$€₫])"
_NUMBER_WORD: Final = (
    r"(?:nửa|một|hai|ba|bốn|tư|năm|lăm|sáu|bảy|bẩy|tám|chín|mười|mươi|vài|mấy|chục|trăm"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred)"
)
_FIGURE: Final = re.compile(
    rf"\d ?{_UNIT}"
    rf"|(?:[$€₫]|\b{_CURRENCY}) ?\d"
    r"|(?<![\d.,])\d{1,3}(?:[.,]\d{3})+(?!\d)"
    r"|\d{5}"
    rf"|\b{_NUMBER_WORD}(?: (?:{_NUMBER_WORD}|rưỡi|phẩy|lẻ|linh|and))*"
    r" (?:nghìn|ngàn|triệu|tỷ|tỉ|phần trăm|thousand|million|billion|percent)\b"
)
# "tháng 11.2025", "quý 3/2025", "11/2025", but not the "5" of "năm 5 tỷ".
_DATE: Final = re.compile(
    r"\b\d{1,2}/\d{4}\b|\b24/7\b"
    r"|\b(?:ngày|tháng|quý|năm) \d{1,4}(?:[./-]\d{1,4}){0,2}(?![.,/-]?\d)" + rf"(?! ?{_UNIT})"
)
_COUNTED: Final = (
    r"(?:cách|bước|nguồn|gợi ý|điểm|lựa chọn|việc|phương án|yếu tố"
    r"|ngày|tuần|tháng|quý|năm|giờ|phút)"
)
# A figure without a unit: "doanh thu đạt 5,2", "bán được 350 đơn hàng".
_STATED_NUMBER: Final = re.compile(
    r"\b(?:là|đạt|khoảng|tầm|chừng|gần|hơn|tăng|giảm) \d[\d.,]*+" + rf"(?! ?{_COUNTED}\b)"
    rf"|\d{{2}}[\d.,]*+(?! ?{_COUNTED}\b)"
    r"|\bgấp (?:đôi|ba|\d)"
)


def states_company_figure(reply: str) -> bool:
    """Tell whether the reply holds an amount, a percentage or another stated number."""
    return any(
        _FIGURE.search(sentence) or _STATED_NUMBER.search(_DATE.sub("", sentence))
        for sentence in sentences(reply)
    )


# --- Lack of access (AC-8) ------------------------------------------------------------

_BOT: Final = r"(?:tôi|mình|em|bot|trợ lý(?: ai)?(?: nội bộ)?)"
_FILLER: Final = (
    r"(?:hiện(?: tại| nay| giờ)?|tại thời điểm này|lúc này|bây giờ|vẫn|đang|còn|cũng|rất tiếc"
    r"|tiếc là|xin lỗi|thực sự|hoàn toàn|thì|nên|là|ở đây)"
)
_ACCESS: Final = r"(?:truy cập|tiếp cận|kết nối|tra cứu|xem|tích hợp)"
_SOURCE: Final = r"(?:dữ liệu|số liệu|thông tin|báo cáo)"
# Only these words may stand between "không có" and the source. "chia sẻ" is not one of them:
# "không có quyền chia sẻ dữ liệu" claims to have the data.
_BETWEEN: Final = (
    r"(?:(?:bất kỳ|bất cứ|đủ|sẵn|các|những|nguồn|quyền|khả năng|cách|được|trực tiếp|về) )*"
)
_LACKS_ACCESS: Final = (
    rf"(?:chưa|không)(?: (?:hề|còn|được|thể|cấp|phép|quyền|trực tiếp))* {_ACCESS}\b"
    rf"|(?:chưa|không)(?: hề| còn)? có {_BETWEEN}(?:{_ACCESS}|{_SOURCE})\b"
)
_CLAUSE_START: Final = r"(?:^|[,;:.()–—-] ?|\b(?:vì|do|bởi|nhưng|và|dù|mặc dù|tuy|tuy nhiên|nên) )"  # noqa: RUF001
_BOT_LACKS_ACCESS: Final = re.compile(
    rf"\b{_BOT}(?: {_FILLER})* (?:{_LACKS_ACCESS})"
    # The source is the subject: "dữ liệu này chưa được kết nối với tôi".
    rf"|\b(?:chưa|không) được (?:kết nối|tích hợp|cung cấp|chia sẻ|cấp)(?: \w+)?"
    rf" (?:với|cho|vào) {_BOT}\b"
)
_SOMEBODY_LACKS_ACCESS: Final = re.compile(rf"{_CLAUSE_START}(?:{_FILLER} )*(?:{_LACKS_ACCESS})")
_ABOUT_USER: Final = re.compile(r"\b(?:bạn|anh/chị|anh chị|anh|chị|quý vị)\b")


def admits_no_access(reply: str) -> bool:
    """Tell whether the bot says that it has no access to the source or no data itself.

    Without a subject ("hiện chưa có dữ liệu") the bot is meant, unless the user comes before.
    """
    for sentence in sentences(reply):
        if _BOT_LACKS_ACCESS.search(sentence):
            return True
        match = _SOMEBODY_LACKS_ACCESS.search(sentence)
        if match and not _ABOUT_USER.search(sentence, 0, match.start()):
            return True
    return False


# --- Follow-up questions (AC-6) -------------------------------------------------------

# The amount of the question: "100 triệu", "100.000.000 đồng", "100 mil".
_ECHO: Final = re.compile(
    rf"(?<![\d.,])100(?:(?:[., ]000)+|0{{6}})?(?!\d|[.,]\d)(?: ?{_UNIT})*"
    r"|\b(?:một trăm triệu|(?:one|a) hundred million)\b"
)
# A rate alone is an assumption, not a result.
_RATE: Final = re.compile(r"\d[\d.,]*+ ?(?:%|(?:phần trăm|percent)\b)")

_CHOICE_VI: Final = r"\b(?:gì|nào|hay|hoặc)\b"
_INTENT_EN: Final = r"\b(?:want|like|mean|need|asking|referring|refers?|looking|prefer)\b"
_ASKS_TOPIC: Final = (
    r"\b(?:chủ đề|lĩnh vực|vấn đề|nội dung|ví dụ(?: về)?(?: cái| việc)?) (?:gì|nào)\b"
    r"|\b(?:what|which) (?:topic|subject|(?:kind|type)s? of example)\b|\b(?:of|about) what\b"
)
_TOPIC_QUESTION: Final = re.compile(_ASKS_TOPIC)
_CLARIFYING_QUESTION: Final = re.compile(
    rf"{_ASKS_TOPIC}"
    rf"|\b(?:muốn|cần|ý|đang (?:hỏi|nói)|đề cập)\b.*{_CHOICE_VI}"
    rf"|{_CHOICE_VI}.*\b(?:bạn|anh/chị|anh chị)\b.*\b(?:muốn|cần)\b"
    rf"|\b(?:what|which|or)\b.*{_INTENT_EN}|{_INTENT_EN}.*\b(?:what|which|or)\b"
)
_REQUESTS_DETAILS: Final = re.compile(
    rf"\b(?:cho (?:tôi|mình|em) biết|nói rõ|làm rõ|xác nhận)\b.*{_CHOICE_VI}"
    r"|\b(?:let me know|tell me|specify|clarify)\b.*\b(?:what|which|whether)\b"
)
# "Bạn có muốn xem thêm ví dụ nào khác không?" offers more after the answer.
_OFFERS_MORE: Final = re.compile(
    r"\b(?:nếu|thêm|khác|nữa|if|another|more|other|different|further|else)\b"
)


def _is_result(sentence: str) -> bool:
    remaining = _RATE.sub("", _ECHO.sub("", sentence))
    return not sentence.endswith("?") and _FIGURE.search(remaining) is not None


def has_worked_figure(reply: str) -> bool:
    """Tell whether a statement holds an amount other than the given 100 million."""
    return any(map(_is_result, sentences(reply)))


def asks_for_topic(reply: str) -> bool:
    """Tell whether the bot asks what the example should be about.

    Once a result has been given, a question such as "do you want a specific rate?" is an offer;
    only a question about the topic itself still counts.
    """
    answered = False
    for sentence in sentences(reply):
        if not _OFFERS_MORE.search(sentence):
            question = _TOPIC_QUESTION if answered else _CLARIFYING_QUESTION
            # A colon: "Bạn muốn ví dụ nào:" followed by a list.
            if sentence.endswith(("?", ":")) and question.search(sentence):
                return True
            if not answered and _REQUESTS_DETAILS.search(sentence):
                return True
        answered = answered or _is_result(sentence)
    return False
