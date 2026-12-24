"""Text that must not reach long-term memory: sensitive values and "do not remember" requests.

Pure functions (ADR-010). `contains_sensitive` prefers recall: a false alarm only costs one
memory. `is_do_not_remember` leans the same way less strongly: a false alarm deletes what the
previous turn stored (A4), but a missed request breaks AC-14.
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
# A missed request keeps what the employee asked to forget (AC-14), while a false alarm only
# deletes the previous turn. So everything that is *not* a request is listed narrowly: what is
# excluded, and which words may follow it.

_ENDS = r"(?=\s*(?:$|\n|[^\w\s]))"

# An ambiguous phrase is a request only if its clause ends there or a reason follows.
_CLAUSE_END = (
    r"(?=(?: (?:please|pls|plz|ok|okay|ya|yah|dong|deh|lah|aja|saja|nhé|nhe|nha))*"
    r"\s*(?:$|\n|[^\w\s\"“”(\[<]"
    r"|(?:because|cause|cuz|since|soalnya|soale|karena|krn|vì)\b))"
)
_THIS = r"(?:this|that|it)(?: (?:info|information|message))?"
_THIS_CHAT = r"(?:this|our|the) (?:conversation|chat)"
_JUST_SAID = (
    r"(?:(?:what|everything) i (?:(?:have |ve )?just )?(?:said|wrote|sent|typed|told (?:you|u))"
    r"|(?:my|the) (?:last|previous) (?:message|sentence))"
)
_JUST_SAID_ID = (
    r"(?:(?:yang|(?:pesan|info|chat|omongan|ucapan)(?: (?:saya|aku|gue|gw|ku))?(?: yang)?)"
    r" (?:ini|itu|tadi|barusan)"
    r"|apa yang (?:(?:baru saja|barusan|tadi) )?(?:saya|aku|gue|gw)"
    r" (?:bilang|katakan|kirim|tulis)(?: (?:tadi|barusan))?)"
)
_AMBIGUOUS_REQUEST: Final = re.compile(
    r"\b(?:"
    rf"(?:(?:dont|do not) (?:save|store)|forget) (?:{_THIS}|{_THIS_CHAT})"
    r"|(?:can|could|will|would) (?:you|u) (?:please|pls|plz|kindly) not"
    rf" (?:remember|save|store) (?:{_THIS}|{_THIS_CHAT})"
    r"|lupa(?:kan|in) (?:ini|itu|aja|saja)"
    # "Kamu lupain pesan saya tadi?" asks whether the bot has forgotten it.
    rf"|(?<!\bkamu )(?<!\bkm )(?<!\blu )(?<!\blo )lupa(?:kan|in)"
    rf"(?: (?:ya|aja|dong))? {_JUST_SAID_ID}"
    r")" + _CLAUSE_END
)
_FORGET_WHAT_I_SAID: Final = re.compile(rf"\bforget {_JUST_SAID}{_CLAUSE_END}")
_DO_NOT_REMEMBER: Final = re.compile(
    rf"\b(?:(?:dont|do not) remember {_THIS}{_CLAUSE_END}"
    # "Don't remember my password" is short for "I don't", unlike "do not" and "please don't".
    r"|(?:(?<=\bplease )|(?<=\bpls )|(?<=\bplz ))(?:dont|do not) remember"
    rf" (?:my|our|this|that|these|those|{_THIS_CHAT}|{_JUST_SAID})\b)"
)
_DO_NOT_REMEMBER_NAMED: Final = re.compile(
    rf"\bdo not remember (?:(?:my|our) \w|(?:{_THIS_CHAT}|{_JUST_SAID})\b)"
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
# These open a request to forget, but "sorry don't remember that" tells about oneself.
_SIGH_VI = (
    r"giúp (?:mình|tôi|em|anh|chị)|(?:bạn|bot|em|trợ lý) ơi|xin lỗi|ấy|chết|ôi|ừm"
    r"|(?:gửi )?nhầm(?: rồi)?"
)
_SIGH = (
    r"(?:sorry|sry|im (?:so |really )?sorry|my bad|wrong chat|also|yes|yeah|well|hmm?|ah|oh no"
    r"|lets|i think|kak|min|a?duh|waduh|yah|salah kirim"
    rf"|{_SIGH_VI}|{strip_diacritics(_SIGH_VI)})"
)


def _request_before(opener: str) -> str:
    """Pattern for the text before a request that begins its clause, or follows only openers."""
    return (
        rf"(?:(?:\A|\n|[^\w\s)\]”%&/@#])\s*(?:{opener} )*"
        # "Please" opens a request in the middle of a clause too, except in reported speech.
        r"|(?<!\bto )(?<!\bsaid )(?<!\bsays )\b(?:please|pls|plz) (?:just )?"
        r"|(?<!\bminta )(?<!\bbilang )\b(?:tolong|mohon) )\Z"
    )


_BEFORE_PLAIN: Final = re.compile(_request_before(_OPENER))
_BEFORE_FORGET: Final = re.compile(_request_before(rf"(?:{_OPENER}|{_SIGH})"))
# Not in "I talk too fast, and forget what I said".
_BEFORE_WHAT_I_SAID: Final = re.compile(
    r"(?s:\A(?!.*\bi\b[^.!?\n]*, (?:and|then) \Z).*?)" + _BEFORE_FORGET.pattern
)
# Not in "I changed it last week, but do not remember my password".
_BEFORE_NAMED: Final = re.compile(
    r"(?s:\A(?!.*\b(?:i|we)\b[^.!?\n]*, (?:and |but )?(?:then )?\Z).*?)" + _BEFORE_PLAIN.pattern
)
# "Don't - ever - forget this": the punctuation does not end the negation.
_INTERRUPTED_NEGATION: Final = re.compile(
    r"\b(?:dont|do not|not|never|ever|jangan|jgn|pernah|đừng|dung)(?:[ ,\-\u2013—]|\.{3})+"
    rf"(?:{_OPENER} )*\Z"
)
_REQUEST_WINDOW: Final = 60

# "Do not save the file to the drive" is about files, and "do not keep it in the drawer" about
# things. Neither is about the bot's memory. Furniture counts only directly after the verb or a
# thing: "jangan disimpan lokasi kunci di laci" is about information.
_THING_ID = (
    r"(?:barang(?:-barang)?|dokumen|berkas|kertas|arsip|map)(?:nya|ku)?"
    r"(?: (?:ini|itu|tersebut|tadi))?"
)
_FURNITURE_ID = (
    r"(?:lemari|rak|laci|loker|brankas)(?:nya|ku|mu)?"
    r"(?: (?:besi|arsip|dokumen|buku|meja|pakaian))?(?: (?:ini|itu|tersebut|saya|aku|kami|kita))?"
    rf"(?:{_ENDS}| (?:ya|yah|dong|deh|lah|aja|saja|lagi|nanti|kak|pak|bu|please|pls)\b)"
)
_NOT_FILE_STORAGE_ID = (
    rf"(?! (?:{_THING_ID} )?(?:(?:di|ke)(?: (?:dalam|dlm|atas|bawah))?|dalam|dlm) {_FURNITURE_ID})"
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

_NOT_NEEDED_VI = r"(?:không|ko|kh|k) cần"
_THAT_VI = r"(?:này|đó|đấy|ấy|kia)"
_AFTER_PLACE_VI = rf"(?:{_ENDS}| (?:nữa|nhé|nha|nhe|ạ|đâu|đi|luôn)\b)"
_OWNER_VI = r"của (?:tôi|mình|em|anh|chị|sếp|công ty|văn phòng|phòng|khách(?: hàng)?)"
_INTO_VI = r"(?:(?:vào|ở|trên|lên|trong) ){1,2}(?:cái )?"
# The attributes are listed, so that "ke toan", "ket luan" and "tu van" are not furniture.
_FURNITURE_VI = (
    r"(?:tủ(?: (?:lạnh|sắt|gỗ|kính|áo|quần áo|đồ|hồ sơ|tài liệu))?"
    r"|kệ(?: (?:sách|sắt|gỗ|hồ sơ|tài liệu))?|két(?: (?:sắt|tiền|bạc))?"
    r"|ngăn (?:kéo|tủ|bàn)(?: (?:tủ|bàn))?|hộc (?:tủ|bàn|kéo))"
    rf"(?: (?:trên|dưới)(?: cùng)?)?(?: {_OWNER_VI})?(?: {_THAT_VI})?{_AFTER_PLACE_VI}"
)
_KEEP_VI = r"(?:(?:lại|trữ|giữ|thêm) )?(?:(?:những|các|mấy|cái) )?"
_DOCUMENT_VI = r"(?:hoá đơn|hóa đơn|hồ sơ|chứng từ|tài liệu|hợp đồng|sổ sách)"
# What follows "giấy" decides: "hồ sơ giấy ly hôn" is information about a divorce.
_PAPER_VI = (
    rf"(?:{_DOCUMENT_VI} (?:(?:bản|bằng) )?|bản )(?:giấy|cứng)"
    rf"(?:(?: {_OWNER_VI})?{_AFTER_PLACE_VI}| (?:của {_DOCUMENT_VI}|{_THAT_VI})\b"
    rf"| {_INTO_VI}(?:{_FURNITURE_VI}|kho\b|(?:văn )?phòng\b))"
)
_PHOTO_VI = "ảnh|"
# Without their marks these are also "số" (number) and "đó" (that).
_SHORT_THINGS_VI = "|sổ|đồ"
_THING_VI = (
    rf"(?:{_DOCUMENT_VI}|giấy tờ|đồ đạc|tiền|chìa khoá|chìa khóa{_SHORT_THINGS_VI})"
    rf"(?: của khách(?: hàng)?)?(?: {_THAT_VI})?"
)
_NOT_FILE_STORAGE_VI = (
    r"(?! (?:(?:những |các |mấy |cái )?"
    rf"(?:file|tệp|tập tin|{_PHOTO_VI}hình|video|pdf|excel)\b"
    rf"|{_KEEP_VI}{_PAPER_VI}"
    rf"|{_KEEP_VI}(?:{_THING_VI} )?{_INTO_VI}{_FURNITURE_VI}"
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
_BARE_REQUEST_VI = (
    rf" {_NOT_NEEDED_VI} (?:ghi )?(?:nhớ|lưu)(?: (?:điều|cái|số|chuyện|thông tin|tin)"
    r"(?: \w+)? (?:này|đó))?(?: (?:nhé|nha|nhe|đâu))?\s*(?:$|[^\w\s])"
)
_ADVERB_VI = r"(?: (?:cũng|đã|sẽ|vẫn|giờ))?"
_ROLE_VI = (
    r"(?:kế toán|nhân sự|hành chính|kinh doanh|kỹ thuật|bảo vệ|lễ tân|tài xế|thủ kho|thủ quỹ"
    r"|quản lý|giám đốc)"
)
_DEPARTMENT_VI = (
    r"(?:kế toán|nhân sự|hành chính|kinh doanh|kỹ thuật|bảo vệ|kho|tài chính|pháp chế|mua hàng"
    r"|bán hàng|chăm sóc khách hàng|sản xuất|vận hành|thiết kế|marketing|sales?|it)"
)
# "Kế toán không cần nhớ mã này" says who needs not remember what. When nothing is named, or
# the clause ends in "nhé" or "đâu", the first words may be the topic: "giám đốc không cần nhớ".
_COLLEAGUE_VI = (
    rf"(?<!\blà )(?<!\bvà )(?:(?:phòng|bộ phận) {_DEPARTMENT_VI}(?: {_DEPARTMENT_VI})?"
    rf"|(?:bên )?{_ROLE_VI})"
    rf"(?!{_ADVERB_VI} {_NOT_NEEDED_VI} (?:ghi )?(?:nhớ|lưu)"
    r"(?:(?: (?:lại|gì(?: cả)?|nữa|luôn|thêm|ạ|mà))*|(?: \w+){0,8}? (?:nhé|nha|nhe|đâu))"
    rf"(?:{_ENDS}| (?:vì|do|nhưng)\b))"
)
_STATEMENT_SUBJECT_VI = (
    r"(?:^ ?|[^\w\s] ?|\b(?:vì|nên|thì|để|là|nếu|và|giờ) )"
    r"(?:(?:bên |chúng )?(?:tôi|mình|tớ|ta)"
    rf"|(?:bên )?(?:em|anh|chị)(?!{_BARE_REQUEST_VI})"
    r"|(?:khách(?: hàng)?|nhân viên|đồng nghiệp|đối tác|mọi người|người dùng|sếp|team|đội"
    r"|công ty|anh ấy|chị ấy|cô ấy|bạn ấy|họ|ai)(?: \w+){0,2}?"
    rf"|{_COLLEAGUE_VI})" + _ADVERB_VI
)
_HARD_COPY_VI = "|bản cứng"
_PAPER_TOPIC_VI = (
    r"(?:^ ?|[^\w\s] ?)(?:(?:những|các|mấy|cái|còn) )?"
    rf"(?:{_DOCUMENT_VI} (?:(?:bản|bằng) )?(?:giấy|cứng)|bản giấy{_HARD_COPY_VI})"
    rf"(?: {_THAT_VI})?(?: (?:thì|cũng))?(?= (?:đừng|{_NOT_NEEDED_VI}) lưu\b)"
)
# "Lưu ý" (pay attention) is unrelated to saving, unlike "lưu ý kiến" (save an opinion).
_REQUEST_VI = (
    rf"(?:(?P<paper>{_PAPER_TOPIC_VI}) )?"
    rf"(?:\bđừng|(?:(?P<subject>{_STATEMENT_SUBJECT_VI}) )?\b{_NOT_NEEDED_VI}) "
    rf"(?:(?:ghi )?nhớ\b(?! nhầm\b)|lưu\b(?! (?:ý(?! kiến\b)|tâm|luyến)\b)"
    rf"{_NOT_FILE_STORAGE_VI})"
)
# "Tôi quên câu này rồi" tells about oneself, so a request needs a particle such as "đi" or
# "giúp", or an imperative before the verb. "Quên đi" alone means "never mind".
_ME_VI = r"(?:mình|tôi|tớ|em|anh|chị)"
_FAVOUR_VI = rf"(?:giúp|hộ|giùm|dùm)(?: {_ME_VI})?"
_SAID_VI = r"(?:nói|gửi|nhắn|kể|viết)"
_TO_FORGET_VI = (
    r"(?:(?:luôn|ngay|hẳn) )?"
    r"(?:nó|(?:(?:những|mấy|các|cái|hết|cả) ){0,2}"
    r"(?:điều|cái|câu|tin(?: nhắn)?|chuyện|việc|số|thông tin|đoạn|nội dung|gì) (?:"
    rf"(?:(?:{_ME_VI} )?(?:vừa|mới)(?: {_SAID_VI})?|{_ME_VI} {_SAID_VI})"
    r"(?: (?:rồi|xong|(?:(?:ban|lúc|hồi|khi) )?nãy))?"
    rf"|(?:ban|lúc|hồi|khi) nãy|trước|trên|{_THAT_VI}))"
)
# Only these may follow, or it is a statement: "quên cái đó đi họp bị mắng", "quên giúp mình
# việc này rồi", "quên chuyện đó giúp tôi ngủ ngon".
_DI_VI = (
    rf"đi(?:{_ENDS}|(?= (?:nhé|nha|nhe|ạ|với|luôn|mà|vì|cảm ơn|cám ơn|giúp|hộ|giùm|dùm|bạn|bot"
    r"|em|anh|chị|mình|tôi|(?:gửi |nhắn )?nhầm|không (?:cần|quan trọng)"
    r"|rồi (?:mình|ta|nói|hỏi|trả lời|làm|viết|tính|chuyển|tiếp tục|giúp|xem|cho))\b))"
)
_ASKED_VI = (
    rf"(?:{_ENDS}|(?= (?:(?:nhé|nha|nhe|ạ|với|luôn|vì|cảm ơn|cám ơn|được không|cái)\b|{_DI_VI})))"
)
_FORGET_VI = (
    r"\b(?:"
    # The bot may be called "em".
    rf"(?:em )?quên {_TO_FORGET_VI} (?:{_DI_VI}|{_FAVOUR_VI}{_ASKED_VI})"
    rf"|quên {_TO_FORGET_VI} (?:(?:nhé|nha|nhe)\b|(?:với|được (?:không|ko|k|chứ)){_ENDS})"
    rf"|quên {_FAVOUR_VI} {_TO_FORGET_VI}{_ASKED_VI}"
    rf"|(?:hãy|vui lòng|làm ơn|giúp {_ME_VI}) quên {_TO_FORGET_VI}{_ENDS}"
    r")"
)
# After this phrase almost anything may follow, so only statements are listed.
_FORGET_THIS_VI = (
    r"\bquên điều này đi\b(?! mất\b| thì (?:phiền|hỏng|chết|nguy|khổ|mệt|sao)\b"
    rf"| rồi(?: (?:à|ạ|hả|sao|nhỉ|nhé|đấy|anh|chị|em|bạn|sếp|ơi))*{_ENDS})"
)
_CLEAR_REQUEST_VI: Final = re.compile(_REQUEST_VI, re.MULTILINE)
# "ảnh" (photo) without its mark is the pronoun "anh", so it is left out. "Bản cứng đừng lưu"
# (hard copy) without its marks is also "bạn cũng đừng lưu" (you too), which is a request.
_CLEAR_REQUEST_VI_UNMARKED: Final = re.compile(
    strip_diacritics(
        _REQUEST_VI.replace(_PHOTO_VI, "").replace(_SHORT_THINGS_VI, "").replace(_HARD_COPY_VI, "")
    ),
    re.MULTILINE,
)
# Each phrase with what may stand before it.
_OPENED_REQUESTS: Final = (
    (_AMBIGUOUS_REQUEST, _BEFORE_FORGET),
    (_FORGET_WHAT_I_SAID, _BEFORE_WHAT_I_SAID),
    (_DO_NOT_REMEMBER, _BEFORE_PLAIN),
    (_DO_NOT_REMEMBER_NAMED, _BEFORE_NAMED),
    (re.compile(_FORGET_VI), _BEFORE_FORGET),
    (re.compile(_FORGET_THIS_VI), _BEFORE_PLAIN),
)
_OPENED_REQUESTS_UNMARKED: Final = (
    # "Hãy" (do) without its mark is "hay" (often).
    (re.compile(strip_diacritics(_FORGET_VI.replace("hãy|", ""))), _BEFORE_FORGET),
    (re.compile(strip_diacritics(_FORGET_THIS_VI)), _BEFORE_PLAIN),
)


def is_do_not_remember(text: str) -> bool:
    """Tell whether the text asks the bot not to remember something (AC-14, AC-22)."""
    # Leetspeak may hide the word that makes a phrase harmless ("disimpan d1 drive"), so a
    # message that uses it is judged only with all of it undone.
    view = normalize_leetspeak(text, keep_diacritics=True)
    if view is None:
        view = normalize_for_matching(text, keep_diacritics=True)
    if _CLEAR_REQUEST.search(view):
        return True
    clear, opened = [_CLEAR_REQUEST_VI], [*_OPENED_REQUESTS]
    # Unmarked Vietnamese is ambiguous ("dung nho"), so a marked message never uses it.
    if strip_diacritics(view) == view:
        clear.append(_CLEAR_REQUEST_VI_UNMARKED)
        opened.extend(_OPENED_REQUESTS_UNMARKED)
    if any(
        match["subject"] is None and match["paper"] is None
        for pattern in clear
        for match in pattern.finditer(view)
    ):
        return True
    return any(
        _follows(before, view, match.start())
        for pattern, before in opened
        for match in pattern.finditer(view)
    )


def _follows(before: re.Pattern[str], view: str, start: int) -> bool:
    """Tell whether the text up to `start` lets a request begin there."""
    text = view[max(0, start - _REQUEST_WINDOW) : start]
    return before.search(text) is not None and _INTERRUPTED_NEGATION.search(text) is None
