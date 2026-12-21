"""Text that must not reach long-term memory: sensitive values and "do not remember" requests.

Pure functions (ADR-010). `contains_sensitive` prefers recall: a false alarm only costs one
memory. `is_do_not_remember` prefers precision: a false alarm deletes earlier memories (A4).
"""

import re
from typing import Final

from lavian.core.text import (
    clean_for_values,
    collapse_spaces,
    normalize_for_matching,
    normalize_leetspeak,
    strip_diacritics,
)

# --- Sensitive values -------------------------------------------------------------------

_CARD_MIN_DIGITS: Final = 13
_CARD_MAX_DIGITS: Final = 19
_DIGIT_GROUPS: Final = re.compile(r"[0-9]+(?:[ .\-][0-9]+)*")
_DIGIT_GROUP: Final = re.compile(r"[0-9]+")


def _digits(count: int) -> str:
    """Pattern for exactly `count` digits, optionally grouped."""
    return rf"[0-9](?:[ .\-]?[0-9]){{{count - 1}}}(?![0-9])"


_OWNER = r"(?:[ \-]?(?:nya|ku)|(?: (?:saya|sy|aku|gue|gw|cua (?:toi|minh|em)))){0,2}"
_SECRET_WORD = (
    r"(?<![^\W_])(?:"
    r"mat khau|mk|ma pin|ma xac thuc|ma xac nhan"
    r"|password|passwd|passcode|pass|pwd|pw|pin|otp"
    r"|one-time code|2fa code|verification code"
    r"|kata sandi|sandi|kode (?:otp|verifikasi|akses))"
)
# What a password usually belongs to: "mật khẩu email của anh", "password for the wifi".
_ACCOUNT = (
    r"(?: (?:(?:cua|cho|vao|for|of|on|to|untuk|buat|di) )?(?:the )?(?:"
    r"wi-?fi|e?mail|gmail|zalo|facebook|fb|telegram|whatsapp|laptop|pc|server|web(?:site)?|app|crm"
    r"|vpn|atm|bank|login|momo|bca"
    r"|dang nhap|tai khoan|may tinh|dien thoai|may|the|ngan hang|cong ty|van phong|phong|moi|cu"
    r"|toi|minh|em|anh|chi|ban|sep|khach(?: hang)?"
    r"|account|computer|phone|card|office|company|admin|root|new|old|my|your|our|his|her"
    r"|akun|kartu|komputer|hp|kantor|perusahaan|masuk|baru|lama|rekening"
    r"|saya|sy|aku|gue|gw|kamu|kami|kita)(?:[ \-]?nya)?\b){1,5}"
)
_ANY_WORDS = r"(?:[ \-(]{1,2}\w+\)?){1,6}"
# Not the colon of a time ("14:30") or of a link ("https://").
_SIGN = r" ?(?:=|(?<![0-9]):|:(?![0-9]))(?!//)"
_VERB = r" (?:la|is|adalah)\b"
_ANY_VALUE = r" ?[^\s][^\n]{2,}[^\s]"
_DIGIT_TOKEN = r"(?=[^\s]*[0-9])[^\s]{3,}[^\s.,;:!?)]"
_SYMBOL_TOKEN = r"(?=[^\s]+[@#$%&*_+=~^!][^\s])[^\s]{4,}"
# The less certain the link between keyword and value, the more the value must look like a
# password: "password policy is important" is an ordinary sentence.
_SECRET_VALUE: Final = re.compile(
    _SECRET_WORD + _OWNER + r"(?:"
    rf"(?:{_ACCOUNT})?(?: ?[:=]|{_VERB}){_ANY_VALUE}"
    rf"|{_ANY_WORDS}{_SIGN}{_ANY_VALUE}"
    rf"|{_ANY_WORDS}{_VERB} (?:{_DIGIT_TOKEN}|{_SYMBOL_TOKEN})"
    rf"|(?: |(?=[0-9])|{_ACCOUNT} ){_DIGIT_TOKEN}"
    r")"
)

# Searched in the value view after casefolding and removing diacritics.
_IDENTITY_PATTERNS: Final = (
    re.compile(
        r"(?<![a-z])(?:cmnd|cccd|can cuoc|chung minh (?:nhan dan|thu))[^0-9]{0,20}"
        rf"(?:{_digits(9)}|{_digits(12)})"
    ),
    re.compile(rf"(?<![a-z])(?:nik|ktp|nomor induk)[^0-9]{{0,20}}{_digits(16)}"),
    # A bare NIK: digits 7-10 are the birth day (plus 40 for women) and month.
    re.compile(
        r"(?<![0-9])[0-9]{6}(?:0[1-9]|[12][0-9]|3[01]|4[1-9]|[56][0-9]|7[01])"
        r"(?:0[1-9]|1[0-2])[0-9]{6}(?![0-9])"
    ),
    re.compile(r"(?<![a-z])(?:ho chieu|passport|paspor|pp no)[^0-9]{0,20}[0-9]{6,9}(?![0-9])"),
    re.compile(
        r"(?<![a-z])(?:token|key|secret)(?![a-z0-9])" + _OWNER + rf"(?:{_ACCOUNT})?(?:{_VERB})?"
        r" ?[:=]? ?[\"']?(?=[a-z_\-]*[0-9])[a-z0-9_\-]{20,}"
    ),
)

_KEY_START = r"(?<![A-Za-z0-9_\-])"
_KEY_END = r"(?![A-Za-z0-9_\-])"
# Searched in the value view, where upper and lower case are still different.
_API_KEY: Final = re.compile(
    _KEY_START + r"(?:"
    r"sk-(?=[A-Za-z_\-]*[0-9])[A-Za-z0-9_\-]{20,}"
    r"|ghp_[A-Za-z0-9]{36,}"
    r"|github_pat_[A-Za-z0-9_]{22,}"
    rf"|AKIA[0-9A-Z]{{16}}{_KEY_END}"
    rf"|AIza[A-Za-z0-9_\-]{{35}}{_KEY_END}"
    r"|xox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"
    r"|(?=[a-z0-9_\-]*[A-Z])(?=[A-Z0-9_\-]*[a-z])(?=[A-Za-z_\-]*[0-9])[A-Za-z0-9_\-]{32,}"
    r")"
    # Telegram bot token.
    rf"|(?<![0-9A-Za-z])[0-9]{{8,10}}:[A-Za-z0-9_\-]{{35}}{_KEY_END}"
)


def contains_sensitive(text: str) -> bool:
    """Tell whether the text holds a password, card, identity number, passport or API key."""
    values = collapse_spaces(clean_for_values(text))
    folded = strip_diacritics(values.casefold())
    return (
        _SECRET_VALUE.search(folded) is not None
        or _SECRET_VALUE.search(normalize_for_matching(text)) is not None
        or any(pattern.search(folded) for pattern in _IDENTITY_PATTERNS)
        or _API_KEY.search(values) is not None
        or _contains_card_number(values)
    )


def _contains_card_number(values: str) -> bool:
    return any(
        _has_card_in_groups(_DIGIT_GROUP.findall(run[0])) for run in _DIGIT_GROUPS.finditer(values)
    )


def _has_card_in_groups(groups: list[str]) -> bool:
    """Try every span of whole groups, so that "4111 1111 1111 1111 12/27" is found."""
    for start in range(len(groups)):
        number = ""
        for group in groups[start:]:
            number += group
            # Also bounds the work: a long row of single digits must not block the event loop.
            if len(number) > _CARD_MAX_DIGITS:
                break
            if len(number) >= _CARD_MIN_DIGITS and _passes_luhn(number):
                return True
    return False


def _passes_luhn(number: str) -> bool:
    digits = [int(char) for char in reversed(number)]
    doubled = (sum(divmod(digit * 2, 10)) for digit in digits[1::2])
    return (sum(digits[::2]) + sum(doubled)) % 10 == 0


# --- "Do not remember" requests ---------------------------------------------------------
# All patterns run on the keyword view with diacritics.

# An ambiguous phrase is a request only if its clause ends there or a reason follows.
_CLAUSE_END = (
    r"(?=(?: (?:please|pls|plz|ok|okay|ya|yah|dong|deh|aja|saja|nhé|nhe|nha))*"
    r"\s*(?:$|\n|[^\w\s\"“”(\[<]"
    r"|(?:because|cause|cuz|since|soalnya|soale|karena|krn|vì)\b))"
)
_AMBIGUOUS_REQUEST: Final = re.compile(
    r"\b(?:"
    r"(?:(?:dont|do not) (?:remember|save|store)|forget) (?:this|that|it)"
    r"(?: (?:info|information|message))?"
    r"|lupa(?:kan|in) (?:ini|itu)|lupain aja"
    r")" + _CLAUSE_END
)
# Words that may open a request, from the start of its clause up to the phrase itself.
# Anything else there is a subject ("people forget this"), a negation ("don't let me forget
# this") or a question about someone ("did Anna forget this?").
_OPENER_VI = (
    r"(?:nhờ|tôi (?:muốn|cần|nhờ)|mình (?:muốn|cần|nhờ)|em (?:muốn|cần|nhờ)) (?:bạn|bot)"
    r"|bạn(?: (?:có thể|nên|cứ))?|hãy|vui lòng|làm ơn|thôi|à|ừ|giúp|xin"
)
_OPENER = (
    r"(?:(?:can|could|will|would) (?:you|u)|(?:you|u) (?:can|should|must)"
    r"|(?:i (?:want|need|would like)|id like) (?:you|u) to|feel free to"
    r"|please|pls|plz|kindly|just|now|ok|okay|oh|so|and|but|then|actually|hey|hi|no|wait|oops"
    r"|nvm|never mind|btw|bot"
    r"|tolong|tlg|mohon|harap|coba|yaudah|ya|oke|eh|maaf|nah|jadi|terus|dan"
    r"|mending(?:an)?|sebaiknya|bisa|boleh"
    # "Udah lupakan ini" is a request; "kamu sudah lupakan ini" asks or tells about the past.
    r"|(?<!\bkamu )(?<!\bkm )(?<!\blu )(?<!\blo )(?:udah|udh|sudah)"
    r"|(?:kamu|km|lu|lo)(?: (?:bisa|boleh|harus|sebaiknya|tolong))?"
    r"|(?:yang|pesan|info|chat) (?:yang )?(?:tadi|barusan|itu|ini)"
    rf"|{_OPENER_VI}|{strip_diacritics(_OPENER_VI)})"
)
_REQUEST_BEFORE: Final = re.compile(
    rf"(?:(?:\A|\n|[^\w\s)\]”%&/@#])\s*(?:{_OPENER} )*"
    # "Please" opens a request in the middle of a clause too, except in reported speech.
    r"|(?<!\bto )(?<!\bsaid )(?<!\bsays )\b(?:please|pls|plz) (?:just )?"
    r"|(?<!\bminta )(?<!\bbilang )\b(?:tolong|mohon) )\Z"
)
# "Don't - ever - forget this": the punctuation does not end the negation.
_INTERRUPTED_NEGATION: Final = re.compile(
    r"\b(?:dont|do not|not|never|ever|jangan|jgn|pernah|đừng|dung)(?:[ ,\-\u2013—]|\.{3})+"
    rf"(?:{_OPENER} )*\Z"
)
_REQUEST_WINDOW: Final = 60

# "Do not save the file to the drive" is about files, not about the bot's memory.
_NOT_FILE_STORAGE_ID = (
    r"(?! (?:(?:di|ke)(?: (?:dalam|dlm))?|dalam|dlm)"
    r" (?:(?:google|one) ?drive|gdrive|drive|dropbox|cloud"
    r"|folder|direktori|server|laptop|komputer|pc|desktop|hp|ponsel|flash ?disk|hard ?disk"
    # Possessive suffixes are written joined to the noun: "di gudangnya".
    r"|hdd|usb|gudang|kontak)(?:nya|ku|mu)?\b)"
)
_CLEAR_REQUEST: Final = re.compile(
    r"\b(?:(?<!\bhave )(?<!\bhas )(?<!\bhad )no need to remember|off the record"
    r"|(?:jangan|jgn|(?:gak|ga|nggak|ngga|gk) usah) "
    rf"(?:diing[ae]t\b|disimp[ae]n\b{_NOT_FILE_STORAGE_ID}))"
)

_PHOTO_VI = "ảnh|"
_NOT_FILE_STORAGE_VI = (
    r"(?! (?:(?:những |các |mấy |cái )?"
    rf"(?:file|tệp|tập tin|{_PHOTO_VI}hình|video|pdf|excel)\b"
    r"|(?:(?!(?:vì|do|nhưng|mà) )\w+ ){0,4}?(?:(?:vào|ở|trên|lên|trong) ){1,2}"
    r"(?:ổ(?: (?:cứng|đĩa|[a-z]))?|thư mục|folder|(?:google |one ?)?drive|gdrive|dropbox"
    r"|icloud|cloud|đám mây|server|máy chủ|máy tính|laptop|desktop|điện thoại|usb"
    r"|danh bạ)\b"
    # "ở kho" later in the clause may be the topic: "đừng lưu chuyện mất hàng ở kho".
    r"|(?:(?:vào|ở|trong) ){0,2}kho\b|(?:(?!(?:vì|do|nhưng|mà) )\w+ ){1,4}?vào (?:trong )?kho\b"
    # Joining spaced letters turns "ở ổ D" into one word.
    r"|ở ?ổ ?[a-z]\b))"
)
# Who does not need to remember, at the start of a clause: "khách không cần nhớ mã đơn" is a
# statement, while "số của khách không cần lưu" is a request. The bot may be called "em", so
# with that pronoun a bare request ("em không cần nhớ điều này nhé") still counts.
_NOT_NEEDED_VI = r"(?:không|ko|kh|k) cần"
_BARE_REQUEST_VI = (
    rf" {_NOT_NEEDED_VI} (?:ghi )?(?:nhớ|lưu)(?: (?:điều|cái|số|chuyện|thông tin|tin)"
    r"(?: \w+)? (?:này|đó))?(?: (?:nhé|nha|nhe|đâu))?\s*(?:$|[^\w\s])"
)
_STATEMENT_SUBJECT_VI = (
    r"(?:^ ?|[^\w\s] ?|\b(?:vì|nên|thì|để|là|nếu|và|giờ) )"
    r"(?:(?:bên |chúng )?(?:tôi|mình|tớ|ta)"
    rf"|(?:bên )?(?:em|anh|chị)(?!{_BARE_REQUEST_VI})"
    r"|(?:khách(?: hàng)?|nhân viên|đồng nghiệp|đối tác|mọi người|người dùng|sếp|team|đội"
    r"|công ty|anh ấy|chị ấy|cô ấy|bạn ấy|họ|ai)(?: \w+){0,2}?)"
    r"(?: (?:cũng|đã|sẽ|vẫn|giờ))?"
)
# "Lưu ý" (pay attention) is unrelated to saving.
_REQUEST_VI = (
    rf"(?:\bđừng|(?:(?P<subject>{_STATEMENT_SUBJECT_VI}) )?\b{_NOT_NEEDED_VI}) "
    rf"(?:(?:ghi )?nhớ\b(?! nhầm\b)|lưu\b(?! (?:ý|tâm|luyến)\b){_NOT_FILE_STORAGE_VI})"
)
_FORGET_VI = r"\bquên điều này đi\b"
_CLEAR_REQUEST_VI: Final = re.compile(_REQUEST_VI, re.MULTILINE)
# "ảnh" (photo) without its mark is the pronoun "anh", so it is left out.
_CLEAR_REQUEST_VI_UNMARKED: Final = re.compile(
    strip_diacritics(_REQUEST_VI.replace(_PHOTO_VI, "")), re.MULTILINE
)
_FORGET_REQUEST_VI: Final = re.compile(_FORGET_VI)
_FORGET_REQUEST_VI_UNMARKED: Final = re.compile(strip_diacritics(_FORGET_VI))


def is_do_not_remember(text: str) -> bool:
    """Tell whether the text asks the bot not to remember something (AC-14, AC-22)."""
    # Leetspeak may hide the word that makes a phrase harmless ("disimpan d1 drive"), so a
    # message that uses it is judged only with all of it undone.
    view = normalize_leetspeak(text, keep_diacritics=True)
    if view is None:
        view = normalize_for_matching(text, keep_diacritics=True)
    if _CLEAR_REQUEST.search(view):
        return True
    clear_vi, forget_vi = [_CLEAR_REQUEST_VI], [_FORGET_REQUEST_VI]
    # Unmarked Vietnamese is ambiguous ("dung nho"), so a marked message never uses it.
    if strip_diacritics(view) == view:
        clear_vi.append(_CLEAR_REQUEST_VI_UNMARKED)
        forget_vi.append(_FORGET_REQUEST_VI_UNMARKED)
    if any(match["subject"] is None for pattern in clear_vi for match in pattern.finditer(view)):
        return True
    return any(
        _opens_as_request(view, match.start())
        for pattern in (_AMBIGUOUS_REQUEST, *forget_vi)
        for match in pattern.finditer(view)
    )


def _opens_as_request(view: str, start: int) -> bool:
    """Tell whether the phrase at `start` opens its clause or follows only request openers."""
    before = view[max(0, start - _REQUEST_WINDOW) : start]
    return (
        _REQUEST_BEFORE.search(before) is not None and _INTERRUPTED_NEGATION.search(before) is None
    )
