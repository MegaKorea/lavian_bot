"""Texts about company documents that are put together from several messages of the catalog."""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Final

from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import Role
from lavian.knowledge.ingestion import IngestOutcome
from lavian.knowledge.types import DocumentFormat, DocumentScope, RejectReason, Scope

if TYPE_CHECKING:
    from lavian.bot.document_dialog import Dialog

# What `unit_count` counts. Text files have nothing to count (B2).
_UNITS: Final = {
    DocumentFormat.PDF: "page",
    DocumentFormat.XLSX: "sheet",
    DocumentFormat.DOCX: "section",
    DocumentFormat.MD: "section",
}


def scope_text(scope: Scope, departments: Mapping[int, str], lang: Lang) -> str:
    """Return who may read a document. The names of departments keep the order of the mapping."""
    if scope.kind == DocumentScope.COMPANY:
        return t("documents.scope_company", lang)
    if scope.kind == DocumentScope.DEPARTMENTS:
        names = [name for number, name in departments.items() if number in scope.department_ids]
    else:
        names = [t(f"documents.role_{role}", lang) for role in Role if role in scope.roles]
    return ", ".join(names)


def report_text(outcome: IngestOutcome, departments: Mapping[int, str], lang: Lang) -> str:
    """Return what the person responsible is told after a document was processed."""
    if outcome.failure:
        key = "retry" if outcome.can_retry else f"reason.{outcome.failure}"
        reason = t(f"documents.{key}", lang, pages=outcome.page_units, free=outcome.free_page_units)
        text = t("documents.failed", lang, title=outcome.title, reason=reason)
        # Documents no longer concern somebody who is not an administrator.
        if outcome.replaced_document_id and outcome.failure != RejectReason.ADMIN_REVOKED:
            text += "\n" + t("documents.old_version_kept", lang)
        return text

    details = [outcome.title, scope_text(outcome.scope, departments, lang)]
    unit = _UNITS.get(outcome.file_format)
    if unit and outcome.unit_count is not None:
        plural = "" if outcome.unit_count == 1 else "s"
        details.append(t(f"documents.{unit}{plural}", lang, count=outcome.unit_count))
    text = t("documents.ready", lang, details=" · ".join(details))
    if outcome.image_pages:
        pages = _page_ranges(outcome.image_pages)
        text += "\n" + t("documents.image_pages", lang, pages=pages)
    return text


def _page_ranges(pages: Sequence[int]) -> str:
    """Write ascending page numbers briefly: "2, 5-9". A file may have hundreds of them."""
    ranges: list[tuple[int, int]] = []
    for page in pages:
        if ranges and page == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], page)
        else:
            ranges.append((page, page))
    return ", ".join(str(first) if first == last else f"{first}-{last}" for first, last in ranges)


def dialog_text(dialog: "Dialog", departments: Mapping[int, str], lang: Lang) -> str:
    from lavian.bot.document_dialog import Step

    if dialog.step == Step.CONFIRM:
        assert dialog.scope
        key = "confirm_change" if dialog.document_id else "confirm"
        return t(
            f"documents.{key}",
            lang,
            title=dialog.title,
            scope=scope_text(dialog.scope, departments, lang),
        )
    if dialog.step == Step.PICK:
        assert dialog.scope
        key = f"pick_{dialog.scope.kind}"
    else:
        key = dialog.step.value
    return t(f"documents.{key}", lang, title=dialog.title)
