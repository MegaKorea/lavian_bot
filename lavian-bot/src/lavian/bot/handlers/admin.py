from lavian.bot.admin_parser import parse_setname, telegram_id
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.service import IdentityService
from lavian.identity.types import InvalidStatusTransition, NotFound, Principal


async def setname(identity: IdentityService, actor: Principal, lang: Lang, args: str) -> str:
    try:
        uid, name = parse_setname(args)
        updated = await identity.set_full_name(actor, uid, name)
    except ValueError:
        return t("admin.setname.usage", lang)
    except InvalidStatusTransition as exc:
        return t(f"admin.error.status_{exc.status.value}", lang)
    except NotFound:
        return t("admin.error.not_found", lang)
    return t("admin.setname.done", lang, telegram_id=uid, full_name=updated.full_name)


async def whois(identity: IdentityService, actor: Principal, lang: Lang, args: str) -> str:
    try:
        uid = telegram_id(args)
    except ValueError:
        return t("admin.whois.usage", lang)
    profile = await identity.get_principal(uid)
    if profile.status is None:
        return t("admin.error.not_found", lang)
    return t(
        "admin.whois.done",
        lang,
        name=profile.full_name or "—",
        dept=profile.department or "—",
        role=profile.role.value,
        status=profile.status.value,
    )
