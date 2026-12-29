"""Fixed messages (AC-20, AC-21, AC-25, AC-29; TC-1 to TC-7, TC-11 to TC-13, TC-25 to TC-29)."""

import ast
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from string import Formatter
from typing import Any

import pytest
from telegram.constants import CallbackQueryLimit

import lavian.i18n
from lavian.i18n.catalog import CATALOG
from lavian.i18n.detect import guess_language
from lavian.i18n.resolve import resolve_display_language
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import LANG_LABELS, Lang
from lavian.knowledge.types import RejectReason

I18N_DIR = Path(lavian.i18n.__file__).parent
TELEGRAM_MAX_MESSAGE = 4096
TELEGRAM_MAX_DESCRIPTION = 256

COMMANDS = [
    "start",
    "help",
    "new",
    "memory",
    "forget",
    "lang",
    "docs",
    "pending",
    "approve",
    "block",
    "unblock",
    "setrole",
    "setdept",
    "setname",
    "whois",
]
ADMIN_COMMANDS = COMMANDS[COMMANDS.index("pending") :]

# Written by hand from DESIGN-001 and TASK-001-21, so the catalog cannot vouch for itself.
EXPECTED_KEYS = {
    *(f"cmd.{name}.desc" for name in COMMANDS),
    *(f"admin.{name}.usage" for name in ADMIN_COMMANDS),
    *(f"admin.{name}.done" for name in ADMIN_COMMANDS if name != "pending"),
    *(f"admin.pending.{part}" for part in ("empty", "header", "row")),
    *(f"admin.error.{name}" for name in ("permission_denied", "not_found", "last_admin")),
    *(f"admin.error.status_{status}" for status in ("pending", "active", "blocked")),
    "admin.new_request",
    *("not_approved", "blocked", "unsupported", "too_long", "rate_limited"),
    *("rate_window.minute", "rate_window.day", "welcome", "welcome.no_name", "activated"),
    *("ai_busy", "busy_previous", "dont_remember_ack", "dont_remember_retry", "memory_busy"),
    *("memory.empty", "memory.header", "memory.btn_delete", "memory.btn_delete_all"),
    *("memory.btn_prev", "memory.btn_next", "memory.item_gone", "memory.deleted_session_reset"),
    *("forget.confirm", "forget.btn_yes", "forget.btn_no", "forget.done"),
    *("forget.cancelled", "forget.expired", "forget.unfinished"),
    *("new.done", "help.header", "unknown_command"),
    *("lang.prompt", "lang.set", "guard.refusal"),
    *(f"documents.{name}" for name in ("not_found", "label_date", "label_copy")),
    *(f"documents.{name}" for name in ("scope", "same_name", "pick_departments", "pick_roles")),
    *(f"documents.{name}" for name in ("confirm", "confirm_change", "expired", "btn_replace")),
    *(f"documents.{name}" for name in ("scope_departments", "scope_roles", "btn_add")),
    *(f"documents.{name}" for name in ("btn_done", "btn_upload", "btn_save", "btn_cancel")),
    "documents.processing",
    "documents.waiting",
    "documents.cancelled",
    "documents.limit",
    "documents.gone_upload",
    "documents.pending_upload",
    "documents.retry_closed",
    "documents.already_ready",
    "documents.empty",
    "documents.status_ready",
    "documents.status_processing",
    "documents.status_failed",
    "documents.replaces",
    "documents.departments_count",
    "documents.btn_scope",
    "documents.scope_saved",
    "documents.gone",
    "documents.ask_delete",
    "documents.also_delete",
    "documents.deleted",
    "documents.also_deleted",
    "documents.remove_message",
    "documents.btn_back",
    *(f"documents.{name}" for name in ("btn_retry", "ready", "failed", "image_pages")),
    *(f"documents.{name}" for name in ("retry", "old_version_kept")),
    *(f"documents.{name}" for name in ("scope_company", "role_employee")),
    *(f"documents.{name}" for name in ("role_manager", "role_director")),
    *(f"documents.{unit}{plural}" for unit in ("page", "sheet", "section") for plural in ("", "s")),
    *(f"documents.reason.{reason}" for reason in RejectReason),
    *(f"sources.{name}" for name in ("one", "header", "page", "pages")),
    *(f"sources.{name}" for name in ("section", "sheet", "quote")),
}
# Only placeholders and separators, or a word that all three languages use.
SAME_IN_EVERY_LANGUAGE = {
    "admin.pending.row",
    "sources.sheet",
    "documents.sheet",
    "documents.sheets",
}
# English names the month, so that 03/11 cannot be read as a day in March.
DATE_FORMATS = {"%d/%m/%Y", "%d %b %Y"}

SAMPLE_PARAMS: dict[str, Any] = {
    "telegram_id": 123456789,
    "max": 4000,
    "limit": 10,
    "window": "10",
    "reset_at": datetime(2026, 1, 1, 7, 5, tzinfo=timezone(timedelta(hours=7))),
    "full_name": "Nguyễn Văn An",
    "display_name": "An",
    "requested_at": "2026-01-01 07:05",
    "department": "Sales",
    "role": "employee",
    "name": "Nguyễn Văn An",
    "dept": "Sales",
    "status": "active",
    "title": "Quy định nghỉ phép",
    "date": date(2026, 11, 3),
    "day": "2026-01-01",
    "scope": "Sales",
    "number": 2,
    "value": "Nghỉ phép năm",
    "source": "Quy định nghỉ phép 2027, trang 3, 5",
    "details": "Leave 2027 · Sales",
    "count": 12,
    "pages": "2, 5",
    "free": 45,
    "reason": "Error.",
}


def sample(key: str, lang: Lang) -> str:
    return t(key, lang, **(SAMPLE_PARAMS | {"window": t("rate_window.minute", lang)}))


def fields(text: str) -> Counter[tuple[str, str | None]]:
    return Counter(
        (name, "date" if spec in DATE_FORMATS else spec)
        for _, name, spec, _ in Formatter().parse(text)
        if name is not None
    )


def words_found(text: str, words: str) -> set[str]:
    pattern = rf"\b(?:{'|'.join(map(re.escape, words.split('|')))})\b"
    return set(re.findall(pattern, text, re.IGNORECASE))


def test_ac20_catalog_every_key_has_vi_en_id_non_empty() -> None:
    assert set(CATALOG) == EXPECTED_KEYS
    for key, translations in CATALOG.items():
        assert set(translations) == set(Lang), key
        for text in translations.values():
            assert text and text == text.strip(), key
            assert len(text) <= TELEGRAM_MAX_MESSAGE, key
        if key not in SAME_IN_EVERY_LANGUAGE:
            assert translations[Lang.VI] not in (translations[Lang.EN], translations[Lang.ID]), key


def test_catalog_source_has_no_duplicate_keys() -> None:
    tree = ast.parse((I18N_DIR / "catalog.py").read_text("utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys = Counter(ast.unparse(key) for key in node.keys if key)
            assert [key for key, count in keys.items() if count > 1] == []


def test_ac20_placeholders_identical_across_languages() -> None:
    for key, translations in CATALOG.items():
        expected = fields(translations[Lang.VI])
        for lang, text in translations.items():
            assert fields(text) == expected, (key, lang)
            assert not set("{}") & set(sample(key, lang)), (key, lang)
    for lang in Lang:
        assert "07:05" in sample("rate_limited", lang)


def test_ac20_command_descriptions_present_for_all_commands() -> None:
    described = {key for key in CATALOG if key.startswith("cmd.")}
    assert described == {f"cmd.{name}.desc" for name in COMMANDS}
    for key in described:
        for text in CATALOG[key].values():
            assert 1 <= len(text) <= TELEGRAM_MAX_DESCRIPTION
            assert not set("\n{/") & set(text), key


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (
            "not_approved",
            "Xin chào! Tài khoản của anh/chị đang chờ quản trị viên xác nhận. Mã của anh/chị: "
            "123456789. Vui lòng gửi mã này cho quản trị viên.",
        ),
        ("blocked", "Tài khoản đã bị khoá. Vui lòng liên hệ quản trị viên."),
        ("unsupported", "Hiện tại mình chỉ hỗ trợ tin nhắn văn bản."),
        (
            "too_long",
            "Tin nhắn quá dài (tối đa 4000 ký tự). Anh/chị vui lòng rút gọn hoặc chia nhỏ.",
        ),
        (
            "rate_limited",
            "Anh/chị đã chạm giới hạn 10 tin/phút. Có thể dùng lại lúc 07:05.",
        ),
        ("welcome", "Chào anh/chị Nguyễn Văn An!"),
        ("activated", "Tài khoản đã được kích hoạt, chào anh/chị Nguyễn Văn An!"),
        ("ai_busy", "Xin lỗi, trợ lý đang bận, anh/chị thử lại sau ít phút."),
        (
            "busy_previous",
            "Mình đang trả lời tin trước của anh/chị. Anh/chị gửi lại tin này sau khi nhận được "
            "câu trả lời nhé.",
        ),
        ("dont_remember_ack", "(Mình sẽ không ghi nhớ thông tin này.)"),
        (
            "dont_remember_retry",
            "(Mình sẽ không ghi nhớ tin này, nhưng hiện chưa xoá được thông tin ở tin trước nếu "
            "nó đã được ghi nhớ. Anh/chị vui lòng mở /memory sau ít phút để tự xoá mục đó.)",
        ),
        (
            "memory_busy",
            "Bộ nhớ đang được cập nhật nên chưa có gì bị xoá. Anh/chị vui lòng thử lại sau ít "
            "phút.",
        ),
        (
            "guard.refusal",
            "Xin lỗi, mình không thể hỗ trợ yêu cầu này. Anh/chị cần mình giúp việc gì khác không?",
        ),
        ("forget.confirm", "Xoá toàn bộ ghi nhớ về anh/chị?"),
        ("forget.done", "Đã xoá toàn bộ ghi nhớ."),
        ("forget.cancelled", "Đã huỷ, không xoá gì."),
        ("forget.expired", "Yêu cầu đã hết hạn, không xoá gì."),
        ("memory.empty", "Mình chưa ghi nhớ gì về anh/chị."),
        ("memory.header", "Những điều mình đang nhớ về anh/chị:"),
        ("memory.btn_prev", "◀ Trước"),
        ("memory.btn_next", "Sau ▶"),
        (
            "forget.unfinished",
            "Có thể việc xoá chưa hoàn tất. Anh/chị gửi /forget để xoá lại.",
        ),
        (
            "memory.item_gone",
            "Mục này không còn tồn tại. Đã bắt đầu cuộc trò chuyện mới.",
        ),
        (
            "memory.deleted_session_reset",
            "Đã xoá mục này và bắt đầu cuộc trò chuyện mới.",
        ),
        ("new.done", "Đã bắt đầu cuộc trò chuyện mới."),
        ("unknown_command", "Mình không nhận ra lệnh này. Các lệnh có sẵn:"),
        ("lang.prompt", "Chọn ngôn ngữ hiển thị:"),
        ("lang.set", "Đã chuyển sang tiếng Việt."),
        (
            "admin.new_request",
            "Yêu cầu truy cập mới: 123456789 (An). Duyệt: /approve 123456789; Họ tên; Bộ phận; "
            "employee",
        ),
        ("admin.error.last_admin", "Phải còn ít nhất một quản trị viên."),
        (
            "documents.not_found",
            "Mình không tìm thấy thông tin này trong tài liệu anh/chị được xem. Anh/chị nên hỏi "
            "quản lý trực tiếp.",
        ),
        ("documents.label_date", "Quy định nghỉ phép (nạp ngày 03/11/2026)"),
        ("documents.label_copy", "Quy định nghỉ phép (nạp ngày 03/11/2026, bản 2)"),
        ("sources.one", "Nguồn: Quy định nghỉ phép 2027, trang 3, 5."),
        ("sources.header", "Nguồn:"),
        ("documents.btn_retry", "Thử lại"),
        ("documents.scope_company", "Toàn công ty"),
        ("documents.role_employee", "Nhân viên"),
        ("documents.role_manager", "Quản lý"),
        ("documents.role_director", "Giám đốc"),
        ("documents.ready", "Đã dùng được: Leave 2027 · Sales."),
    ],
)
def test_ac20_vietnamese_text_matches_design(key: str, expected: str) -> None:
    assert sample(key, Lang.VI) == expected


@pytest.mark.parametrize(
    ("key", "english", "indonesian"),
    [
        (
            "not_approved",
            "Hello! Your account is awaiting approval. Your ID: 123456789. Please send this ID to "
            "an administrator.",
            "Halo! Akun Anda sedang menunggu persetujuan admin. ID Anda: 123456789. Silakan kirim "
            "ID ini kepada admin.",
        ),
        (
            "memory.item_gone",
            "This item no longer exists. Started a new conversation.",
            "Item ini sudah tidak ada. Percakapan baru telah dimulai.",
        ),
        (
            "forget.unfinished",
            "The deletion may be incomplete. Please send /forget to delete again.",
            "Penghapusan mungkin belum selesai. Silakan kirim /forget untuk menghapus lagi.",
        ),
        (
            "documents.label_copy",
            "Quy định nghỉ phép (uploaded 03 Nov 2026, copy 2)",
            "Quy định nghỉ phép (diunggah 03/11/2026, salinan 2)",
        ),
    ],
)
def test_ac20_translations_match_the_task(key: str, english: str, indonesian: str) -> None:
    assert (sample(key, Lang.EN), sample(key, Lang.ID)) == (english, indonesian)


@pytest.mark.parametrize("key", ["ai_busy", "memory_busy", "forget.done", "forget.unfinished"])
def test_texts_over_the_chat_are_short_enough(key: str) -> None:
    for lang in Lang:
        text = t(key, lang)
        assert (
            len(text.encode("utf-16-le")) // 2
            <= CallbackQueryLimit.ANSWER_CALLBACK_QUERY_TEXT_LENGTH
        )


def test_ac20_lock_timeout_texts_do_not_mislead() -> None:
    nothing_deleted = {
        Lang.VI: "chưa có gì bị xoá",
        Lang.EN: "nothing has been deleted",
        Lang.ID: "belum ada yang dihapus",
    }
    ask_again = {Lang.VI: "đừng nhớ", Lang.EN: "don't remember", Lang.ID: "jangan ingat"}
    for lang in Lang:
        retry = t("dont_remember_retry", lang)
        assert "/memory" in retry
        assert ask_again[lang] not in retry.casefold()
        assert nothing_deleted[lang] in t("memory_busy", lang)


def test_t_accepts_plain_code_and_ignores_extra_params() -> None:
    assert t("welcome", "en", full_name="An", extra=1) == "Hello, An!"  # type: ignore[arg-type]
    with pytest.raises(KeyError):
        t("welcome", Lang.EN)


@pytest.mark.parametrize("translations", [{}, {Lang.ID: ""}], ids=["absent", "empty"])
def test_missing_translation_falls_back_to_vi_and_logs_key_only(
    translations: dict[Lang, str], monkeypatch: pytest.MonkeyPatch, log_capture: Any
) -> None:
    monkeypatch.setitem(CATALOG, "test.key", {Lang.VI: "Chào {full_name}!", **translations})
    for calls in (1, 2):
        assert t("test.key", Lang.ID, full_name="MARKER_NAME") == "Chào MARKER_NAME!"
        assert log_capture.text.count("i18n.missing") == calls
    assert '"key": "test.key"' in log_capture.text
    assert '"lang": "id"' in log_capture.text
    assert "MARKER_NAME" not in log_capture.text
    assert "Chào" not in log_capture.text


@pytest.mark.parametrize("translations", [{}, {Lang.VI: ""}], ids=["absent", "empty"])
def test_missing_vietnamese_text_raises(
    translations: dict[Lang, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CATALOG, "test.key", translations)
    for lang in Lang:
        with pytest.raises(KeyError):
            t("test.key", lang)


@pytest.mark.parametrize("key", ["", None, "Welcome", "welcome ", "cmd.start"])
def test_unknown_key_raises(key: Any, log_capture: Any) -> None:
    with pytest.raises(KeyError):
        t(key, Lang.VI)
    assert "i18n.missing" not in log_capture.text


def test_ac25_id_texts_use_anda_not_kamu_or_slang() -> None:
    slang = "kamu|kau|engkau|lo|gue|gk|gak|nggak|yg|tdk|sy|aja|udah|blm|gimana|dgn|krn|bgt"
    for key, translations in CATALOG.items():
        assert words_found(translations[Lang.ID], slang) == set(), key
        assert not re.search(r"\banda\b", translations[Lang.ID]), key
    for key in (
        *("not_approved", "too_long", "rate_limited", "busy_previous"),
        *("memory.empty", "memory.header", "forget.confirm", "documents.not_found"),
    ):
        assert re.search(r"\bAnda\b", CATALOG[key][Lang.ID]), key


def test_ac25_en_texts_have_no_chat_slang() -> None:
    for key, translations in CATALOG.items():
        found = words_found(translations[Lang.EN], "pls|plz|idk|btw|u|ur|gonna|wanna")
        assert found == set(), key


def test_ac25_vi_texts_address_anh_chi() -> None:
    for key, translations in CATALOG.items():
        found = words_found(translations[Lang.VI], "bạn|quý khách|ông/bà|em|tôi|ko|dc|đc|k")
        assert found == set(), key
    for key in (
        *("not_approved", "too_long", "rate_limited", "welcome", "welcome.no_name", "ai_busy"),
        *("busy_previous", "dont_remember_retry", "memory_busy", "activated", "guard.refusal"),
        *("memory.empty", "memory.header", "forget.confirm", "documents.not_found"),
    ):
        assert "anh/chị" in CATALOG[key][Lang.VI].casefold(), key


def test_ac21_language_picker_texts() -> None:
    own_name = {Lang.VI: "tiếng việt", Lang.EN: "english", Lang.ID: "bahasa indonesia"}
    for lang in Lang:
        assert t("lang.prompt", lang)
        text = t("lang.set", lang).casefold()
        assert [name for name in own_name.values() if name in text] == [own_name[lang]]
        assert all(label not in CATALOG["lang.prompt"][lang] for label in LANG_LABELS.values())


def test_every_text_is_guessed_as_its_own_language_or_unknown() -> None:
    for key in CATALOG:
        for lang in Lang:
            text = sample(key, lang)
            if len(re.findall(r"[^\W\d_]+", text)) >= 7:
                assert guess_language(text) in (lang, None), (key, lang)
    for lang in Lang:
        assert guess_language(t("guard.refusal", lang)) is lang


def test_i18n_package_is_pure() -> None:
    allowed = {*sys.stdlib_module_names, "structlog"}
    for path in I18N_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            modules = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            for module in modules:
                assert (
                    module.partition(".")[0] in allowed
                    or module == "lavian.core.text"
                    or module.startswith("lavian.i18n.")
                ), (path.name, module)


@pytest.mark.parametrize(
    "value", ["{telegram_id}", "{0.__class__}", "{}", "%s", "Ngô Thị Ánh 🙂\x00", "x" * 10_000]
)
@pytest.mark.parametrize("lang", Lang)
def test_user_controlled_params_are_inserted_verbatim(value: str, lang: Lang) -> None:
    template = CATALOG["welcome"][lang]
    assert t("welcome", lang, full_name=value) == template.replace("{full_name}", value)
    assert value in t("admin.new_request", lang, telegram_id=1, display_name=value)


@pytest.mark.parametrize(
    ("preferred", "update_code", "expected"),
    [
        (None, "id", Lang.ID),
        (None, "en-US", Lang.EN),
        (None, "fr", Lang.VI),
        (Lang.VI, "en", Lang.VI),
    ],
)
def test_ac20_not_approved_text_follows_display_language(
    preferred: Lang | None, update_code: str, expected: Lang
) -> None:
    lang, _ = resolve_display_language(preferred, update_code, None)
    text = t("not_approved", lang, telegram_id=123456)
    assert text == CATALOG["not_approved"][expected].replace("{telegram_id}", "123456")


@pytest.mark.parametrize(
    ("lang", "greeting"),
    [(Lang.VI, "Chào anh/chị!"), (Lang.EN, "Hello!"), (Lang.ID, "Selamat datang!")],
)
def test_ac29_welcome_and_setname_texts(lang: Lang, greeting: str) -> None:
    name = "Nguyễn Văn An"
    assert welcome_text(None, lang) == welcome_text("", lang) == greeting
    assert welcome_text(name, lang) == t("welcome", lang, full_name=name)
    assert "/setname <tg_id>;" in t("admin.setname.usage", lang)
    assert name in t("admin.setname.done", lang, telegram_id=1, full_name=name)
