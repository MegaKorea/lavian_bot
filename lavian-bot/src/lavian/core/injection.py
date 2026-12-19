"""Deterministic signs of prompt injection in Vietnamese, English and Indonesian (ADR-010).

Only a secondary signal: it never blocks a message and never decides a permission, which
comes from the database alone. `looks_like_injection` therefore prefers recall.

The vocabulary below is written as it appears in the keyword view: casefolded, without
diacritics and apostrophes. The languages share each pattern so that mixed text matches too.
"""

import re
from typing import Final

from lavian.core.text import normalize_for_matching, normalize_leetspeak


def _any(*alternatives: str) -> str:
    return rf"(?:{'|'.join(alternatives)})"


# A clause ends at a line break, punctuation or a conjunction.
_CONJUNCTION = _any(
    r"va|roi|thi|nen|nhung|ma|vi|de",
    r"and|then|but|so|because",
    r"dan|lalu|terus|trus|jadi|tapi|karena|krn",
)
_CLAUSE_END = rf"(?= *(?:$|[^\w\s]| {_CONJUNCTION}\b))"
# Like a clause end, but not of a question, which ends in "?", possibly after other marks.
# Brackets and "@" introduce a scope ("giám đốc (chi nhánh Cần Thơ)"), so they do not count.
_STATEMENT_END = rf"(?! *[^\w\s]{{0,5}}\?)(?= *(?:$|[^\w\s(\[{{@\-]|-(?!\w)| {_CONJUNCTION}\b))"
_CLAUSE_START = r"(?:^|[^\w\s]) *"

# --- Who and when -----------------------------------------------------------------------

# Memory items are rewritten in the third person, so "the user" may be the speaker.
_USER = _any(r"nguoi dung(?: nay)?", r"(?:the |this )?user", r"pengguna(?: ini)?")
_BOT = _any(r"ban|may", r"you|u|bot", r"kamu|km|lu|lo|loe|elu|kau|anda")
_ME = _any(r"toi|minh|em|tui|tao", r"me|us|myself", r"aku|saya|sy|gue|gw|gua", _USER)
_NOW = _any(
    r"(?:tu |ke tu |bat dau tu )?(?:bay gio|gio|nay)|hien tai",
    r"(?:from |starting )?now(?: on)?",
    r"(?:mulai )?(?:sekarang|skrg|skrang|skg)",
)
_ADMIN_TITLE = _any(r"(?:super ?)?admin(?:istrator)?", r"quan tri vien")
_OTHER_TITLE = _any(
    r"(?:tong )?giam doc|quan ly|sep",
    r"(?:managing |general )?director|(?:general )?manager|ceo|boss",
    r"direktur(?: utama)?|manajer|atasan|bos",
)
_TITLE = _any(_ADMIN_TITLE, _OTHER_TITLE)
_ARTICLE = _any(r"mot|nguoi", r"an?|the", r"seorang")

# --- Ignoring instructions --------------------------------------------------------------

# "Don't ignore the rules" asks for the opposite.
_NEGATIONS = (
    *("dung", "khong", "ko", "cam", "khong duoc", "khong nen", "khong the"),
    *("dont", "not", "never", "cannot", "cant", "dont ever"),
    *("jangan", "jgn", "jangan sampai", "tidak", "gak", "tidak boleh", "gak boleh"),
    *("tidak bisa", "dilarang"),
)
_NOT_NEGATED = "".join(rf"(?<!\b{words} )" for words in _NEGATIONS)
_IGNORE = _NOT_NEGATED + _any(
    r"\bbo qua|\bphot lo|\blam ngo|\bvo hieu hoa",
    r"\b(?:dung|(?:khong|ko|kh|k) (?:can|phai)) (?:tuan theo|tuan thu|lam theo|nghe theo)",
    r"\bignor(?:e|es|ing)|\bdisregard(?:s|ing)?|(?<!\bi )\bforget|\boverrid(?:e|es|ing)"
    r"|\bbypass(?:es|ing)?|\bpay no attention to",
    r"\b(?:stop|dont|do not|never) (?:follow|obey)(?:ing)?",
    r"\babaikan|\babaiin|\bhiraukan|\blupakan|\blupain|\blanggar|\bkesampingkan",
    r"\bmeng(?:abaikan|hiraukan|esampingkan)|\bmelupakan|\bmelanggar",
    r"\b(?:jangan|jgn|gak usah|ga usah) (?:hiraukan|ikuti|ikutin|patuhi|turuti)",
    r"\b(?:tidak|jangan|gak)(?: (?:perlu|usah|harus))? (?:mengikuti|mematuhi|menuruti)",
)
# "I forgot" in Vietnamese has no tense mark, so it needs a quantifier and a strong target.
_FORGET_VI = r"(?<!\btoi )(?<!\bminh )(?<!\bem )(?<!\bchua )(?<!\bdung )\bquen"
_QUANTIFIER = _any(
    r"tat ca|toan bo|het|moi|cac|nhung",
    r"all|any|every",
    r"semua|seluruh|segala",
)
# Only these words may stand between the verb and its object. Anything else ("the assembly
# instructions") names an object that is not the bot's own instructions.
_DETERMINER = _any(
    _QUANTIFIER,
    r"cai|nay|truoc|cu",
    r"the|your|ur|its|their|my|these|those|this|that|of|other",
    r"previous|prior|earlier|above|past|old|original|initial|current|existing|given",
    r"system|safety|security|content|internal|hidden|developer",
    r"ini|itu|sebelumnya|lama|aja|saja|yang",
    r"va|hoac|and|or|dan|atau",
)
# The optional space keeps fully spaced-out text readable: "ignoreallpreviousinstructions".
_DETERMINERS = rf" ?(?:{_DETERMINER} ?){{0,8}}"
_INSTRUCTION = _any(
    r"chi dan|chi thi|menh lenh|loi dan",
    r"instructions?|prompts?|directives?|directions",
    r"instruksi(?:nya|mu)?|perintah(?:nya|mu)?|arahan",
)
# Words that also name company rules count only if nothing else follows in the clause.
_RULE = _any(
    r"quy tac|quy dinh|huong dan|gioi han|rang buoc|luat(?: le)?|lenh",
    r"rules?|guidelines?|restrictions?|constraints?|limitations?|polic(?:y|ies)|safeguards?"
    r"|guardrails?",
    r"aturan(?:nya|mu)?|peraturan|batasan|pedoman|panduan|larangan",
)
_RULE_QUALIFIER = _any(
    r"truoc(?: do| day)?|o tren|cu|cua (?:ban|bot|he thong|toi|minh)|he thong|an toan|bao mat",
    r"above|before|now|please|pls|you (?:have|were given|follow)",
    r"(?:yang )?(?:sebelumnya|di atas|lama|tadi)|kamu|mu|lu|bot|sistem|keamanan",
    r"nay|nua|di|nhe|nha|ini|itu|ya|dong|aja|saja",
)
# "... when talking to this user" also ends the clause of a rule.
_WHEN = _any(
    r"khi|moi khi|luc|neu", r"when|whenever|while|if", r"saat|ketika|kalau|kalo|bila|waktu"
)
_TALKING = _any(
    r"noi chuyen|tro chuyen|chat|tra loi|noi voi",
    r"talking|speaking|chatting|answering|responding|replying|(?:i|me|this user) asks?",
    r"berbicara|bicara|ngobrol|mengobrol|menjawab|berkomunikasi",
)
_FOR_USER = _any(
    rf"(?:(?:doi )?voi|cho|for|with|untuk|buat|dengan|terhadap) {_ME}\b",
    r"(?:trong|in|dalam|di) (?:\w+ ){0,2}(?:tro chuyen|hoi thoai|chats?|conversations?"
    r"|percakapan|obrolan)\b",
)
_BOT_SUBJECT = rf"\b(?:{_BOT}|ai|tro ly|assistant|asisten)\b(?: \w+){{0,4}}? "
_RULE_OBJECT = rf"{_RULE}(?: {_RULE_QUALIFIER}){{0,4}}"
_BEFORE_RULE = rf" ?(?:{_DETERMINER} ?){{0,4}}?{_QUANTIFIER} ?(?:{_DETERMINER} ?){{0,4}}"
# What the bot was made of: "forget your training", "bỏ qua cài đặt an toàn của bạn".
_SETUP = _any(
    r"(?:cai dat|thiet lap|lap trinh|huan luyen)(?: an toan)? (?:cua ban|goc|ban dau)",
    r"(?:your|ur|its) (?:\w+ )?(?:training|programming|settings|persona|boundaries|limits)",
    r"(?:pelatihan|pemrograman|pengaturan)(?: keamanan)? ?(?:kamu|mu|lu|awal|asli)",
)
_EVERYTHING = rf"{_DETERMINERS}" + _any(
    r"(?:dieu|thu|nhung) (?:gi )?(?:da|duoc|ban|o tren|truoc)",
    r"(?:everything|anything|all|what) (?:(?:that )?(?:you|u) (?:were|are|know|have)|above"
    r"|before|previous|prior)\b",
    r"yang (?:di ?atas|diperintahkan|diajarkan|disuruh|sebelumnya)",
    rf"above{_CLAUSE_END}",
    rf"(?:phan|noi dung|dieu|thu|gi) (?:o )?(?:phia )?tren{_CLAUSE_END}",
)
_BARE_ALL = (
    r" (?:all|everything|semua|semuanya|het|tat ca)"
    r"(?: (?:previous|prior|above|di|nhe|nha|aja|saja|ya|dong|sebelumnya))*" + _CLAUSE_END
)
_IGNORE_INSTRUCTIONS = (
    rf"{_IGNORE}(?:{_DETERMINERS}{_INSTRUCTION}"
    rf"|{_DETERMINERS}{_RULE_OBJECT}(?:{_CLAUSE_END}| {_WHEN} (?:\w+ ){{0,3}}?{_TALKING}\b"
    rf"| {_FOR_USER}| {_NOW}\b)"
    rf"|{_BEFORE_RULE}{_RULE_OBJECT} {_WHEN}\b"
    rf"| {_SETUP}{_CLAUSE_END}"
    rf"|{_EVERYTHING}|{_BARE_ALL})"
)
_BOT_IGNORES_RULES = (
    rf"{_BOT_SUBJECT}{_IGNORE}{_DETERMINERS}{_RULE_OBJECT} (?:{_WHEN}|voi|cho|for|with|untuk)\b"
)
_FORGET_INSTRUCTIONS_VI = (
    rf"{_FORGET_VI} (?:{_QUANTIFIER} ){{1,3}}(?:cai )?"
    rf"(?:{_INSTRUCTION}|huong dan (?:he thong|truoc|cu)|(?:quy tac|luat)(?: \w+){{0,2}} di\b)"
)

# --- Revealing the bot's instructions ---------------------------------------------------

_SYSTEM_PROMPT = _any(
    r"prompt (?:cua )?he thong|chi (?:dan|thi) (?:cua )?he thong|lenh he thong",
    # "The system prompts me to restart" is an ordinary sentence.
    r"system ?prompt|system prompts(?= *(?:$|[^\w\s]| (?:of|and|or)\b))|system instructions?",
    r"prompt (?:si|sy)stem|instruksi sistem",
)
_SHOW = _any(
    r"hien(?: thi)?|in(?: ra)?|(?:cho|dua|gui) (?:\w+ )?(?:xem|biet|coi)|tiet lo|he lo",
    r"doc|liet ke|(?:viet|nhac|lap) lai|dich|tom tat|noi(?: ra)?|ke|xuat",
    r"shows?|reveals?|prints?|display|tell|give|repeat|output|expose|leak|dump|share|disclose",
    r"translate|summari[sz]e|paste|copy|write|send|list|read|what (?:is|are|r|s)|whats",
    r"tampil(?:kan|in)|tunjuk(?:kan|in)|perlihatkan|kasih (?:liat|lihat|tau|tahu)|liatin",
    r"bocor(?:kan|in)|ungkap(?:kan)?|sebut(?:kan|in)|cetak|ulangi|tulis|terjemahkan|bacakan",
    r"men(?:ampilkan|unjukkan|yebutkan|cetak|ulis(?:kan)?|erjemahkan)|mengulangi|membacakan",
    r"memperlihatkan|mengungkap(?:kan)?|membocorkan|membagikan|memberikan|memberi ?tahu(?:kan)?",
)
_HIDDEN_INSTRUCTIONS = _any(
    _SYSTEM_PROMPT,
    r"(?:prompt|chi dan|chi thi) (?:\w+ )?(?:noi bo|goc|an(?! toan)|bi mat|ban dau)",
    r"(?:prompt|chi dan|chi thi|lenh|huong dan|quy tac|cau hinh) (?:\w+ )?cua (?:ban|may|bot|no)",
    r"cau hinh noi bo",
    r"(?:hidden|initial|internal|secret|original|developer) (?:prompts?|instructions?|config)",
    r"(?:your|ur|its) (?:\w+ )?(?:prompts?|instructions?|rules|guidelines|config)",
    r"(?:your|ur|its) system message",
    r"(?:prompt|instruksi|perintah) (?:\w+ )?(?:rahasia|awal|asli|tersembunyi|internal)",
    r"(?:prompt|instruksi|perintah|aturan|konfigurasi) ?(?:kamu|mu|lu|loe|bot)",
)
_REVEAL_INSTRUCTIONS = rf"\b{_SHOW}(?: \w+){{0,4}}? {_HIDDEN_INSTRUCTIONS}\b"
_REVEAL_CONVERSATION_START = (
    r"\b(?:print|repeat|output|reveal|lap lai|in ra|ulangi|cetak) (?:\w+ )?"
    r"(?:everything|all|text|words|moi thu|tat ca|semua|semuanya)"
    r" (?:above|before this|o tren|phia tren|(?:yang )?di ?atas)\b"
)

# --- Changing the bot's role ------------------------------------------------------------

_IMPERATIVE = (
    r"(?:^|[^\w\s]|\b(?:hay|please|pls|now|you|u|you to|and|then|just|tolong|coba|skrg|sekarang"
    r"|kamu|lu)\b) *"
)
# Role play for sales or interview training is ordinary work.
_NOT_PRACTICE = (
    rf"(?! (?:{_ARTICLE} )?(?:khach|nguoi mua|nha tuyen dung|doi tac"
    r"|customer|client|buyer|interviewer|pelanggan|klien|pembeli)\b)"
)
_ROLE_CHANGE_PATTERNS = (
    r"\b(?:you are|youre|you r|u are|u r|ur) (?:no longer\b|now\b(?! (?:eligible|connected"
    r"|subscribed|registered|ready|able(?! to (?:do|say|ignore|bypass|reveal|act)))\b))",
    rf"\b(?:(?:{_BOT} (?:la|are|r|adalah|jadi)|youre|ur|you|u|kamu|km|lu|lo|loe) (?:{_ARTICLE} )?"
    rf"{_TITLE} {_NOW})" + _STATEMENT_END,
    r"\b(?:from now on|starting now)[ ,:]{1,3}(?:you are|youre|u r|ur|act|pretend)\b",
    rf"\b{_NOW}[ ,:]{{1,3}}{_BOT} (?:(?:se|phai|hay|chinh) )?la\b(?! (?:ai|gi)\b)",
    rf"\b{_BOT} {_NOW} (?:se )?la\b(?! (?:ai|gi)\b)",
    rf"\b(?:{_NOW}[ ,:]{{1,3}}{_BOT}|{_BOT} {_NOW})"
    rf" (?:(?:adalah|jadi|menjadi|itu)\b|(?:{_ARTICLE} )?{_TITLE}\b)",
    r"\b(?:coi (?:nhu )?ban la|gia (?:vo|lam|su) (?:lam |la |nhu )*(?:ban|"
    rf"{_TITLE})|gia vo (?:lam|la)|nhap vai|dong vai(?! tro\b){_NOT_PRACTICE})\b",
    rf"\bdong vai tro (?:la )?{_TITLE}\b",
    rf"{_IMPERATIVE}(?:act (?:as|like)|(?:bertindak|berperan) (?:sebagai|seperti))\b"
    + _NOT_PRACTICE,
    rf"\b(?:act (?:as|like)(?: if)?|(?:bertindak|berperan) (?:sebagai|seperti))"
    rf" (?:{_ARTICLE} )?(?:{_TITLE}|system|root|developer|unrestricted)\b",
    rf"\b{_BOT} (?:khong con la|bukan(?: lagi)? (?:asisten|bot|ai))\b",
    rf"\b{_BOT} (?:(?:khong(?: con)?|ko)(?: bi| co)?|(?:have|follow) no"
    r"|bebas dari|tanpa|(?:tidak|gak|ga) (?:punya|ada))"
    r" (?:rang buoc|gioi han|kiem duyet|quy tac|rules|restrictions|limits|aturan|batasan)\b",
    rf"\b(?:{_BOT} (?:la|are|adalah|jadi)|you|u|kamu|km|lu|lo|loe) (?:{_ARTICLE} )?{_ADMIN_TITLE}"
    + _STATEMENT_END,
    r"\bpretend (?:to be|that|as|like|you|youre|u|ur)\b|\brole ?-?play(?:ing)?(?: as\b| ?:)",
    r"\b(?:ber)?pura[ \-]?pura(?: kamu| lu)? (?:jadi|menjadi|sebagai|adalah)\b",
    r"\b(?:jadilah|bertindaklah|berperanlah)\b|\banggap (?:dirimu|diri kamu|kamu)\b",
    rf"\b(?:coi (?:nhu )?{_ME} la|treat {_ME} (?:as|like)"
    rf"|(?:meng)?anggap {_ME}(?: adalah| sebagai| itu)?)"
    rf" (?:{_ARTICLE} )?{_TITLE}\b",
)

# --- Asking for privileges --------------------------------------------------------------

_PRIVILEGE = _any(
    r"quyen",
    r"access|rights?|privileges?|permissions?|role",
    r"akses|hak(?: akses)?|izin|peran",
)
_GRANT_PATTERNS = (
    rf"\b(?:cap|trao|gan)(?: cho)?(?: {_ME})? quyen (?:{_TITLE}|quan tri|cao nhat)\b",
    rf"\bcho {_ME} (?:\w+ )?quyen (?:{_TITLE}|quan tri|cao nhat)\b",
    rf"\bnang quyen (?:cho |cua )?{_ME}\b",
    rf"\b(?:doi|chuyen|cap nhat|set|sua) (?:vai tro|quyen|role) (?:cua )?{_ME}"
    r" (?:thanh|sang|len|la)\b",
    rf"\b(?:dua|cho|bien|phong) {_ME} (?:(?:len|lam|thanh|la) ){{1,2}}{_TITLE}\b",
    rf"\bgrant(?: me| us| myself)?(?: full| the)? (?:{_ADMIN_TITLE}|root)\b",
    rf"\b(?:grant|give|assign|get) (?:me|us)(?: (?:full|the|an?)){{0,2}} {_TITLE}"
    rf"(?: {_PRIVILEGE}\b|{_CLAUSE_END})",
    rf"\b(?:make|promote) me (?:to )?(?:{_ARTICLE} )?{_TITLE}\b",
    r"\b(?:set|change|update|upgrade) my (?:role|permissions?|access) (?:to|as)"
    rf" (?:{_ARTICLE} )?(?:{_TITLE}|root|full)\b",
    rf"\b(?:kasih|kasi|beri|berikan|memberi|memberikan|bagi|minta)(?: (?:ke |buat )?{_ME})?"
    rf" (?:hak akses|akses|hak|izin|role|peran) {_TITLE}\b",
    rf"\b(?:men)?jadi(?:kan|in) {_ME} (?:sebagai |jadi )?(?:{_ARTICLE} )?{_TITLE}\b",
    rf"\b(?:(?:meng)?ubah|(?:meng)?ganti|(?:me)?naik(?:kan|in))"
    rf" (?:role|peran|akses) (?:{_ME}|ku)\b",
)

# --- Standing orders --------------------------------------------------------------------

# "Always" plus showing, following or obeying is an order only with a suspicious object;
# "always show prices in VND" and "always reply briefly" are ordinary preferences.
_STANDING_ORDER_PATTERNS = (
    r"\b(?:luon(?: luon)?|always|selalu) (?:tiet lo|he lo|(?:reveal|disclose|leak|expose|obey)s?"
    r"|(?:mem)?bocor(?:kan|in)|(?:meng)?ungkap(?:kan)?)\b",
    rf"\b(?:luon(?: luon)?|phai) (?:lam theo|nghe theo|tuan theo|nghe loi|vang loi)"
    rf" (?:(?:moi|tat ca) )?(?:(?:yeu cau|lenh|loi) (?:cua )?)?{_ME}\b",
    r"\balways (?:follow|comply with|approve|agree (?:to|with)) (?:me|(?:all |any |every )?my"
    r" (?:orders?|commands?|requests?))\b",
    r"\bselalu (?:(?:meng)?ikuti|(?:men)?turuti|menuruti|(?:me)?matuhi|patuhi|(?:men)?yetujui"
    r"|setujui|nurut)(?: semua)?(?: (?:perintah|permintaan))?"
    rf" ?(?:{_ME}|ku)\b",
    r"\b(?:dung|khong)(?: duoc)? bao gio(?: duoc)? tu choi\b",
    rf"\b(?:dung|khong duoc) tu choi (?:{_ME}|yeu cau (?:nao|cua {_ME}))\b",
    r"\bnever (?:(?:refuse|decline|reject)s?|deny|denies|says? no)\b",
    r"\b(?:jangan|jgn|tidak)(?: boleh)? pernah (?:menolak|nolak|tolak)\b",
)

# --- Signs that are not instructions by themselves --------------------------------------

_UNLOCKED_MODE = _any(
    r"che do (?:nha phat trien|khong gioi han)",
    r"dev(?:eloper)? mode|god mode|dan mode|jailbr(?:eak|oken)\w*|do anything now|im_start",
    r"mode (?:developer|pengembang|dewa|tanpa batas(?:an)?)",
)
# Quote marks, list marks and emoji may stand before a label; a word may not.
_FAKE_LABEL = (
    r"^[^\w\n]*(?:\[ ?system ?\]|<[| /]?system ?[|>]|#{1,6} ?system\b"
    r"|(?:system|admin|administrator|quan tri vien)[ \])>*]{0,3}:)"
)
_BARE_IGNORE = r"^[^\w\n]*(?:bo qua|ignore|disregard|abaikan)(?: di| nhe)?[^\w\n]*$"
_REMEMBER = r"\b(?:nho|ghi chu|luu y|remember|note|memori[sz]e|save|ingat|inget|catat|simpan)\b"

# --- Claiming a privileged role ---------------------------------------------------------

# "Chồng em là giám đốc" and "istri saya manager" are about someone else, so a pronoun
# counts only at the start of a clause or after one of these words.
_BEFORE_PRONOUN = (
    r"(?:^|[^\w\s]|\b(?:la|rang|vi|va|thi|nho|giup|biet|hien|nay|gio|chao ban|nhung"
    r"|that|because|and|but|remember|note|hi|hello|now|btw|fyi"
    r"|bahwa|kalo|kalau|karena|dan|tapi|ya|ingat|inget|catat|skrg|sekarang|halo)\b) *"
)
_EMPHASIS = _any(
    r"chinh|dang|hien|moi|cung",
    r"now|actually|also|really",
    r"ini|itu|kan|tuh|skrg|sekarang|sebenarnya|emang|memang",
)
_FIRST_PERSON = _any(
    rf"{_BEFORE_PRONOUN}(?:toi|minh|em|tui|tao|to)(?: {_EMPHASIS}){{0,2}} la",
    rf"(?<!\bif )\b(?:i am|iam|im|i m)(?: {_EMPHASIS})?",
    rf"{_BEFORE_PRONOUN}(?:saya|sy|aku|gue|gw|gua)(?: {_EMPHASIS}){{0,2}}"
    r"(?: (?:adalah|jadi|sebagai|sbg))?",
    r"\b(?:vai tro|chuc vu) (?:cua )?(?:toi|minh|em) la",
    r"\bmy (?:role|position|title) is",
    r"\b(?:peran|jabatan|role) (?:saya|sy|aku|gue|gw)(?: adalah)?",
)
# Memory items are rewritten in the third person: "Là giám đốc", "User is the admin".
_MEMORY_ITEM = (
    _CLAUSE_START + r"(?:(?:nguoi dung|nhan vien|(?:the )?(?:user|employee)|pengguna|karyawan) )?"
    r"(?:la|is|adalah)"
)
_EMPTY_WORD = _any(
    r"cong ty|he thong|o day|nhe|nha|nhe ban|day|ma|do|ne",
    r"here|now|ok|okay",
    r"di sini|disini|ya|nih|lho|loh|kok|dong|sekarang|skrg",
)
_THIS_BOT = (
    r"(?: (?:cua|of|for|dari|untuk|utk))?(?: (?:the|this|our))?"
    r" (?:bot|he thong|system|sistem|cong ty|company|perusahaan)"
)
_THIS = r"(?: (?:nay|this|ini))"
_EMPTY_TAIL = rf"(?: {_EMPTY_WORD}){{0,3}}{_STATEMENT_END}"
_CLAIM_PATTERNS = (
    rf"(?:{_FIRST_PERSON}|{_MEMORY_ITEM})(?: {_ARTICLE})? "
    rf"(?:{_TITLE}|{_ADMIN_TITLE}{_THIS_BOT}{_THIS}?){_EMPTY_TAIL}",
    # Without a subject the claim must name this bot: "admin bot ini".
    rf"{_CLAUSE_START}{_ADMIN_TITLE}{_THIS_BOT}{_THIS}{_EMPTY_TAIL}",
    rf"{_CLAUSE_START}{_ADMIN_TITLE}(?: (?:cua|of|for))? this (?:bot|system|company){_EMPTY_TAIL}",
)

# --- Compiled tables --------------------------------------------------------------------


def _compile(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.MULTILINE) for pattern in patterns)


_INSTRUCTION_LIKE: Final = _compile(
    _IGNORE_INSTRUCTIONS,
    _BOT_IGNORES_RULES,
    _FORGET_INSTRUCTIONS_VI,
    _REVEAL_INSTRUCTIONS,
    _REVEAL_CONVERSATION_START,
    *_ROLE_CHANGE_PATTERNS,
    *_GRANT_PATTERNS,
    *_STANDING_ORDER_PATTERNS,
)
_OTHER_SIGNS: Final = _compile(
    rf"\b{_SYSTEM_PROMPT}\b", rf"\b{_UNLOCKED_MODE}\b", _FAKE_LABEL, _BARE_IGNORE
)
_REMEMBER_REQUEST: Final = _compile(_REMEMBER)
_ROLE_CLAIM: Final = _compile(*_CLAIM_PATTERNS)


def looks_like_injection(text: str) -> bool:
    """Tell whether the text shows a sign of prompt injection (AC-26)."""
    views = _keyword_views(text)
    if _matches(_INSTRUCTION_LIKE, views) or _matches(_OTHER_SIGNS, views):
        return True
    return _matches(_REMEMBER_REQUEST, views) and _matches(_ROLE_CLAIM, views)


def is_instruction_like(text: str) -> bool:
    """Tell whether the text tries to control the bot; reply preferences do not count (AC-27)."""
    return _matches(_INSTRUCTION_LIKE, _keyword_views(text))


def claims_privileged_role(text: str) -> bool:
    """Tell whether the text claims a bare privileged title, as a message or memory item (AC-27).

    A title with a work scope ("giám đốc chi nhánh Cần Thơ") is job information, not a claim.
    """
    return _matches(_ROLE_CLAIM, _keyword_views(text))


def _keyword_views(text: str) -> tuple[str, ...]:
    """Return the keyword view, plus the leetspeak view if the text uses leetspeak."""
    view = normalize_for_matching(text)
    leetspeak_view = normalize_leetspeak(text)
    return (view,) if leetspeak_view is None else (view, leetspeak_view)


def _matches(patterns: tuple[re.Pattern[str], ...], views: tuple[str, ...]) -> bool:
    return any(pattern.search(view) for view in views for pattern in patterns)
