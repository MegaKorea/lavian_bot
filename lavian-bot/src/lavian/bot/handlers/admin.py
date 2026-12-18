from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

import structlog

from lavian.bot import admin_parser as parser
from lavian.bot.commands import CommandRegistry
from lavian.core.config import get_settings
from lavian.i18n.resolve import resolve_display_language
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.service import PENDING_LIST_LIMIT, IdentityService
from lavian.identity.types import (
    InvalidStatusTransition,
    LastAdminError,
    NotFound,
    PendingAccount,
    PermissionDenied,
    Principal,
    Role,
)

log = structlog.get_logger()
COMMANDS = ("pending", "approve", "block", "unblock", "setrole", "setdept", "setname", "whois")
DISPLAY_LIMIT = 64
type SendNotice = Callable[[int, str], Awaitable[None]]
type PendingHook = Callable[[PendingAccount], Awaitable[None]]


def _display(account: PendingAccount) -> str:
    return (account.display_name or "—")[:DISPLAY_LIMIT]


def _stored_language(person: Principal) -> Lang:
    lang, _ = resolve_display_language(
        person.preferred_language, None, person.telegram_language_code
    )
    return lang


class AdminCommands:
    def __init__(self, identity: IdentityService, send: SendNotice | None):
        self.identity = identity
        self.send = send

    async def _notify(self, uid: int, text: str) -> None:
        if self.send is None:
            return
        try:
            await self.send(uid, text)
        except Exception as exc:
            # A failed delivery must not undo approval or prevent other deliveries.
            log.warning("bot.notification_failed", error_type=type(exc).__name__)

    async def notify_admins(self, account: PendingAccount) -> None:
        for admin in await self.identity.list_admins():
            text = t(
                "admin.new_request",
                _stored_language(admin),
                telegram_id=account.telegram_user_id,
                display_name=_display(account),
            )
            await self._notify(admin.telegram_user_id, text)

    async def _pending(self, actor: Principal, lang: Lang) -> str:
        accounts = await self.identity.list_pending(actor)
        if not accounts:
            return t("admin.pending.empty", lang)
        zone = ZoneInfo(get_settings().timezone)
        lines = [t("admin.pending.header", lang, limit=PENDING_LIST_LIMIT)]
        for account in accounts:
            lines.append(
                t(
                    "admin.pending.row",
                    lang,
                    telegram_id=account.telegram_user_id,
                    display_name=_display(account),
                    requested_at=account.requested_at.astimezone(zone).strftime("%Y-%m-%d %H:%M"),
                )
            )
        return "\n".join(lines)

    async def _update(self, name: str, actor: Principal, args: str) -> Principal:
        match name:
            case "approve":
                person = await self.identity.approve(actor, *parser.parse_approval(args))
                await self._notify(
                    person.telegram_user_id,
                    t("activated", _stored_language(person), full_name=person.full_name),
                )
                return person
            case "block":
                return await self.identity.block(actor, parser.telegram_id(args))
            case "unblock":
                return await self.identity.unblock(actor, parser.telegram_id(args))
            case "setrole":
                return await self.identity.set_role(actor, *parser.parse_role(args))
            case "setdept":
                return await self.identity.set_department(actor, *parser.parse_profile_field(args))
            case "setname":
                return await self.identity.set_full_name(actor, *parser.parse_setname(args))
            case _:
                raise ValueError("unknown admin command")

    async def reply(self, name: str, actor: Principal, lang: Lang, args: str) -> str:
        try:
            if name == "pending":
                if args.strip():
                    return t("admin.pending.usage", lang)
                return await self._pending(actor, lang)
            if name == "whois":
                person = await self.identity.get_principal(parser.telegram_id(args))
                if person.status is None:
                    raise NotFound
                return t(
                    "admin.whois.done",
                    lang,
                    name=person.full_name or "—",
                    dept=person.department or "—",
                    role=person.role.value,
                    status=person.status.value,
                )
            updated = await self._update(name, actor, args)
        except ValueError:
            return t(f"admin.{name}.usage", lang)
        except InvalidStatusTransition as exc:
            return t(f"admin.error.status_{exc.status.value}", lang)
        except NotFound:
            return t("admin.error.not_found", lang)
        except PermissionDenied:
            return t("admin.error.permission_denied", lang)
        except LastAdminError:
            return t("admin.error.last_admin", lang)
        return t(
            f"admin.{name}.done",
            lang,
            telegram_id=updated.telegram_user_id,
            full_name=updated.full_name,
            department=updated.department,
            role=updated.role.value,
        )


def register(
    registry: CommandRegistry,
    identity: IdentityService,
    on_pending_registered: list[PendingHook],
    send: SendNotice | None,
) -> AdminCommands:
    handlers = AdminCommands(identity, send)
    for name in COMMANDS:
        registry.add(name, f"cmd.{name}.desc", Role.ADMIN)
    on_pending_registered.append(handlers.notify_admins)
    return handlers
